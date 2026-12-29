"""Run the real-time backtest and the current nowcast.

    python -m nowcast.run --data data/nowcast

Each month m from January 2012 gets two nowcasts for each county:

- early: on the day BLS publishes the national rate for month m
  (approximately four weeks before the county rates);
- late: on the day BLS publishes the state rate for month m
  (approximately ten days before the county rates).

Each nowcast uses only the data that existed on its day (the ALFRED
vintages). Each one is scored against the first published county value.
October 2025 has no county value, because BLS did not collect the
household survey data for that month.

Writes backtest.csv.gz (one row for each county, month and horizon),
current.csv (the newest nowcast of each county) and summary.json.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from nowcast.model import ERROR_MONTHS, MODELS, bma_weights, log_density, predictions
from nowcast.realtime import BASE_YEAR, Vintages, month_label

FIRST_TARGET = (2012 - BASE_YEAR) * 12  # January 2012
Z90 = 1.645
NEVER = np.iinfo(np.int64).max


def day_label(day: int) -> str:
    return str(np.datetime64(int(day), "D"))


def run(data: Path) -> dict:
    series = pd.read_csv(data / "series.csv", dtype={"fips": str})
    table = pd.read_csv(data / "vintages.csv.gz")
    claims_ids = set(series["state_claims"])
    V = Vintages(table, weekly=claims_ids)
    meta = json.loads((data / "inputs.json").read_text(encoding="utf-8"))

    nat_day, _ = V.first_release("UNRATENSA")
    state_day = {s: V.first_release(r)[0] for s, r in series.groupby("state")["state_rate"].first().items()}
    county_first = {sid: V.first_release(sid) for sid in series["series_id"]}

    released = np.where(nat_day < NEVER)[0]
    last_target = int(released.max())
    snapshots: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    history: dict[tuple[str, str], list[dict]] = {}
    rows = []

    for m in range(FIRST_TARGET, last_target + 1):
        for horizon in ("early", "late"):
            for state, group in series.groupby("state"):
                day = nat_day[m] if horizon == "early" else state_day[state][m]
                if day == NEVER:
                    continue
                if day not in snapshots:
                    snapshots[day] = V.snapshot(day)
                values, claims = snapshots[day]
                county = values[[V.row[s] for s in group["series_id"]]]
                national = values[V.row["UNRATENSA"]]
                state_rate = values[V.row[group["state_rate"].iloc[0]]]
                with np.errstate(divide="ignore", invalid="ignore"):
                    claims_log = np.log(claims[V.claims_row[group["state_claims"].iloc[0]]])
                # A county whose rate for month m was already out is not a nowcast.
                todo = ~np.isfinite(county[:, m])
                if not todo.any():
                    continue
                p = predictions(county, national, claims_log, state_rate, m, late=horizon == "late")
                available = [k for k in MODELS if k in p and np.isfinite(p[k][0][todo]).any()]
                if not available:
                    continue
                key = (state, horizon)
                past = [h for h in history.get(key, []) if h["resolved"] <= day]
                sd = {}
                for k in available:
                    errs = [h["errors"][k] for h in past[-ERROR_MONTHS:] if k in h["errors"]]
                    errs = np.concatenate(errs) if errs else np.array([])
                    errs = errs[np.isfinite(errs)]
                    sd[k] = float(np.sqrt(np.mean(errs ** 2))) if errs.size >= 30 else p[k][1][1]
                    sd[k] = max(sd[k], 0.05)
                w = bma_weights(past, available)
                level = {k: p[k][0] for k in available}
                mean = sum(w[k] * level[k] for k in available)
                var = sum(w[k] * (sd[k] ** 2 + (level[k] - mean) ** 2) for k in available)
                actual = np.array([county_first[s][1][m] for s in group["series_id"]])
                actual_day = np.array([county_first[s][0][m] for s in group["series_id"]])
                naive = np.array([county[i, L] if L >= 0 else np.nan for i, L in enumerate(p["last"])])
                for i, (_, c) in enumerate(group.iterrows()):
                    if not todo[i] or not np.isfinite(mean[i]):
                        continue
                    row = {
                        "month": month_label(m), "horizon": horizon, "fips": c["fips"], "state": state,
                        "nowcast_day": day_label(day), "last_month": month_label(int(p["last"][i])),
                        "actual": actual[i], "naive": naive[i],
                        "bma": mean[i], "bma_sd": float(np.sqrt(var[i])),
                    }
                    for k in MODELS:
                        row[k] = level[k][i] if k in level else np.nan
                        row[f"w_{k}"] = w.get(k, 0.0)
                    rows.append(row)
                if np.isfinite(actual[todo]).any():
                    resolved = int(actual_day[todo & np.isfinite(actual)].max())
                    history.setdefault(key, []).append({
                        "month": m, "resolved": resolved,
                        "log_density": {k: log_density(actual[todo], level[k][todo], sd[k]) for k in available},
                        "errors": {k: (level[k] - actual)[todo] for k in available},
                    })

    back = pd.DataFrame(rows)
    back.to_csv(data / "backtest.csv.gz", index=False, float_format="%.4f",
                compression={"method": "gzip", "mtime": 0})
    summary = summarize(back, series, meta)
    current = current_nowcast(back, series)
    current.to_csv(data / "current.csv", index=False, float_format="%.4f")
    summary["current"] = {
        "month": current["month"].iloc[0], "horizon": current["horizon"].iloc[0],
        "nowcast_day": current["nowcast_day"].iloc[0], "counties": int(len(current)),
    }
    (data / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def scores(frame: pd.DataFrame) -> dict:
    out = {"nowcasts": int(len(frame))}
    for k in ["naive", *MODELS, "bma"]:
        e = (frame[k] - frame["actual"]).dropna()
        if len(e):
            out[k] = {"rmse": float(np.sqrt((e ** 2).mean())), "mae": float(e.abs().mean()),
                      "within_half_point": float((e.abs() <= 0.5).mean()), "n": int(len(e))}
    lo, hi = frame["bma"] - Z90 * frame["bma_sd"], frame["bma"] + Z90 * frame["bma_sd"]
    ok = frame["actual"].notna()
    out["coverage90"] = float(((frame["actual"] >= lo) & (frame["actual"] <= hi))[ok].mean())
    return out


def summarize(back: pd.DataFrame, series: pd.DataFrame, meta: dict) -> dict:
    scored = back[back["actual"].notna()]
    by_year = {}
    for (year, horizon), g in scored.groupby([scored["month"].str[:4], "horizon"]):
        s = scores(g)
        by_year.setdefault(year, {})[horizon] = {
            k: s[k]["rmse"] for k in ("naive", "seasonal", "bma") if k in s}
    weights = (back.groupby(["month", "horizon", "state"])[[f"w_{k}" for k in MODELS]]
               .first().reset_index().to_dict(orient="records"))
    return {
        "counties": int(series["fips"].nunique()),
        "months": [back["month"].min(), back["month"].max()],
        "scored_months": [scored["month"].min(), scored["month"].max()],
        "overall": {h: scores(g) for h, g in scored.groupby("horizon")},
        "excluding_2020_2021": {h: scores(g) for h, g in
                                scored[~scored["month"].str[:4].isin(["2020", "2021"])].groupby("horizon")},
        "by_state": {f"{s}-{h}": scores(g) for (s, h), g in scored.groupby(["state", "horizon"])},
        "by_year": by_year,
        "weights": weights,
        "vintages_loaded_utc": meta.get("loaded_utc"),
        "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def current_nowcast(back: pd.DataFrame, series: pd.DataFrame) -> pd.DataFrame:
    """The newest month without county values, with the late nowcast where it exists."""
    open_rows = back[back["actual"].isna()]
    month = open_rows["month"].max()
    rows = open_rows[open_rows["month"] == month]
    horizon = "late" if (rows["horizon"] == "late").any() else "early"
    rows = rows[rows["horizon"] == horizon].copy()
    rows["lo90"] = rows["bma"] - Z90 * rows["bma_sd"]
    rows["hi90"] = rows["bma"] + Z90 * rows["bma_sd"]
    names = series.set_index("fips")["region"]
    rows.insert(3, "county", rows["fips"].map(names))
    return rows.sort_values("fips")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default="data/nowcast", type=Path)
    args = parser.parse_args(argv)
    summary = run(args.data)
    for h, s in summary["overall"].items():
        print(h, {k: round(v["rmse"], 3) for k, v in s.items() if isinstance(v, dict)},
              "coverage90", round(s["coverage90"], 3), "n", s["nowcasts"])
    print("current:", summary["current"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
