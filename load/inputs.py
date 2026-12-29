"""Build the model inputs: one row for each county, in data/inputs.csv.

    python -m load.inputs --out data

The period is the five years of the newest ACS 5-year release, for example
2020-2024. The covariates are means over the same five years:

- LAUS: the annual average unemployment rate.
- QCEW: the average annual pay, and the employment for each person.
- IRS SOI: the median adjusted gross income of the tax returns. IRS
  publishes each year approximately two years later, so the newest years of
  the period can be absent.

SAIPE is the check. The file keeps the geometric mean of the SAIPE values
over the same five years, and the SAIPE value of the last year.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from load import acs, irs, laus, qcew, saipe
from load.common import LoadError, api_key, http_client

Z90 = 1.645  # The ACS margins of error are at the 90 percent level.


def summarize(acs_frame, saipe_frame, laus_frame, qcew_frame, irs_frame, acs_year: int) -> pd.DataFrame:
    """Join the sources into one row for each ACS county."""
    years = range(acs_year - 4, acs_year + 1)
    frame = acs_frame.copy()
    frame["direct_se"] = frame["direct_moe"] / Z90
    frame["direct_cv"] = frame["direct_se"] / frame["direct"]

    lau = laus_frame[laus_frame["year"].isin(years)]
    lau = lau.groupby("fips").agg(unemployment_rate=("unemployment_rate", "mean"),
                                  laus_years=("year", "nunique"))
    qc = qcew_frame[qcew_frame["year"].isin(years)].dropna(subset=["employment"])
    qc = qc.groupby("fips").agg(avg_pay=("avg_pay", "mean"), employment=("employment", "mean"),
                                qcew_years=("year", "nunique"))
    ir = irs_frame[irs_frame["year"].isin(years)].dropna(subset=["median_agi"])
    ir = ir.groupby("fips").agg(median_agi=("median_agi", "mean"), irs_years=("year", "nunique"))

    sp = saipe_frame[saipe_frame["year"].isin(years)].dropna(subset=["saipe"]).copy()
    sp["log_saipe"] = sp["saipe"].map(math.log)
    sp_mean = sp.groupby("fips").agg(log_saipe=("log_saipe", "mean"), saipe_years=("year", "nunique"))
    sp_mean["saipe_mean"] = sp_mean.pop("log_saipe").map(math.exp)
    last = sp[sp["year"] == acs_year].set_index("fips")[["saipe", "saipe_moe"]]
    last.columns = ["saipe_last", "saipe_last_moe"]

    frame = frame.set_index("fips").join(lau).join(qc).join(ir).join(sp_mean).join(last).reset_index()
    frame["emp_per_capita"] = frame["employment"] / frame["population"]
    for col in ("laus_years", "qcew_years", "irs_years", "saipe_years"):
        frame[col] = frame[col].fillna(0).astype(int)
    return frame[
        ["fips", "state_fips", "state", "county", "population",
         "direct", "direct_moe", "direct_se", "direct_cv", "top_coded",
         "unemployment_rate", "avg_pay", "emp_per_capita", "median_agi",
         "laus_years", "qcew_years", "irs_years",
         "saipe_mean", "saipe_years", "saipe_last", "saipe_last_moe"]
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="data", type=Path)
    parser.add_argument("--acs-year", type=int, help="ACS 5-year end year. Default: the newest.")
    parser.add_argument("--raw", type=Path, help="Also save the source tables here.")
    args = parser.parse_args(argv)

    census_key = api_key("CENSUS_API_KEY")
    bls_key = api_key("BLS_API_KEY")
    with http_client() as client:
        year = args.acs_year or acs.newest_year(client, census_key, datetime.now(timezone.utc).year - 1)
        print(f"ACS 5-year: {year - 4}-{year}")
        acs_frame = acs.fetch(client, census_key, year)
        print(f"ACS: {len(acs_frame)} counties")
        years = list(range(year - 4, year + 1))
        saipe_frame = saipe.fetch(client, census_key, years)
        print(f"SAIPE: {len(saipe_frame)} county-years")
        qcew_frame = qcew.fetch(client, years)
        print(f"QCEW: {len(qcew_frame)} county-years")
        irs_frame = irs.fetch(client, years)
        print(f"IRS SOI: {len(irs_frame)} county-years, years {sorted(irs_frame['year'].unique().tolist())}")
        laus_frame, laus_messages = laus.fetch(client, bls_key, acs_frame["fips"].tolist(), years[0], years[-1])
        print(f"LAUS: {len(laus_frame)} county-years, {len(laus_messages)} messages")

    if args.raw:
        args.raw.mkdir(parents=True, exist_ok=True)
        for name, table in (("acs", acs_frame), ("saipe", saipe_frame), ("qcew", qcew_frame),
                            ("irs", irs_frame), ("laus", laus_frame)):
            table.to_csv(args.raw / f"{name}.csv", index=False)

    frame = summarize(acs_frame, saipe_frame, laus_frame, qcew_frame, irs_frame, year)
    check(frame)
    args.out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.out / "inputs.csv", index=False, float_format="%.6g")
    meta = {
        "acs_year": year,
        "period": [years[0], years[-1]],
        "counties": int(len(frame)),
        "missing": {
            "direct": int(frame["direct"].isna().sum()),
            "direct_moe": int(frame["direct_moe"].isna().sum()),
            "unemployment_rate": int(frame["unemployment_rate"].isna().sum()),
            "avg_pay": int(frame["avg_pay"].isna().sum()),
            "median_agi": int(frame["median_agi"].isna().sum()),
            "saipe_mean": int(frame["saipe_mean"].isna().sum()),
        },
        "top_coded": int(frame["top_coded"].sum()),
        "irs_years": sorted(int(y) for y in irs_frame["year"].unique()),
        "laus_messages": sorted(set(laus_messages))[:20],
        "loaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (args.out / "inputs.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta["missing"]))
    return 0


def check(frame: pd.DataFrame) -> None:
    """Stop the load when the inputs are not complete enough to publish."""
    if not 3000 <= len(frame) <= 3300:
        raise LoadError(f"inputs: {len(frame)} counties; expected about 3,144")
    if frame["direct"].notna().mean() < 0.99:
        raise LoadError("inputs: more than 1 percent of counties have no ACS value")
    for col in ("unemployment_rate", "avg_pay", "median_agi", "saipe_mean"):
        if frame[col].notna().mean() < 0.97:
            raise LoadError(f"inputs: more than 3 percent of counties have no {col}")


if __name__ == "__main__":
    raise SystemExit(main())
