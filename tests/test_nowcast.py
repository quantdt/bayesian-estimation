"""Tests of the real-time data, the nowcast models and the stored nowcast results."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from load import fred
from nowcast import model
from nowcast.realtime import Vintages, month_index, to_day

DATA = Path(__file__).resolve().parent.parent / "data" / "nowcast"


def vintage_table() -> pd.DataFrame:
    # One county value that BLS revised, and one month (2025-10) with no value.
    rows = [
        ("C", "2024-01-01", 3.0, "2024-03-01", "2024-08-31"),
        ("C", "2024-01-01", 3.4, "2024-09-01", "9999-12-31"),
        ("C", "2024-02-01", 3.1, "2024-04-01", "9999-12-31"),
        ("C", "2025-10-01", np.nan, "2026-01-16", "9999-12-31"),
        ("W", "2024-01-06", 100.0, "2024-01-11", "9999-12-31"),
        ("W", "2024-01-13", 110.0, "2024-01-18", "9999-12-31"),
        ("W", "2024-01-20", 120.0, "2024-01-25", "9999-12-31"),
        ("W", "2024-01-27", 130.0, "2024-02-01", "9999-12-31"),
    ]
    return pd.DataFrame(rows, columns=["series_id", "date", "value", "realtime_start", "realtime_end"])


def test_snapshot_keeps_only_the_values_known_on_the_day():
    v = Vintages(vintage_table(), weekly={"W"})
    jan, feb = month_index(pd.Series(["2024-01-01", "2024-02-01"]))
    values, claims = v.snapshot(int(to_day(["2024-05-01"])[0]))
    assert values[v.row["C"], jan] == 3.0
    assert values[v.row["C"], feb] == 3.1
    values, _ = v.snapshot(int(to_day(["2024-10-01"])[0]))
    assert values[v.row["C"], jan] == 3.4  # the revised value
    values, _ = v.snapshot(int(to_day(["2024-03-15"])[0]))
    assert np.isnan(values[v.row["C"], feb])  # not published yet
    assert claims[v.claims_row["W"], jan] == pytest.approx(115.0)  # mean of four weeks


def test_claims_need_four_weeks():
    v = Vintages(vintage_table(), weekly={"W"})
    jan = month_index(pd.Series(["2024-01-01"]))[0]
    _, claims = v.snapshot(int(to_day(["2024-01-26"])[0]))  # three weeks known
    assert np.isnan(claims[v.claims_row["W"], jan])


def test_first_release_is_the_earliest_value():
    v = Vintages(vintage_table(), weekly={"W"})
    day, value = v.first_release("C")
    jan = month_index(pd.Series(["2024-01-01"]))[0]
    assert value[jan] == 3.0
    assert day[jan] == to_day(["2024-03-01"])[0]


def test_fill_single_gaps_fills_only_one_month_gaps():
    a = np.array([1.0, np.nan, 3.0, np.nan, np.nan, 6.0, np.nan])
    out = model.fill_single_gaps(a, upto=6)
    assert out[1] == 2.0
    assert np.isnan(out[3]) and np.isnan(out[4])  # a two-month gap stays
    assert np.isnan(out[6])  # the target month is never filled


def test_seasonal_norm_is_the_median_of_five_years():
    months = 12 * 6 + 1
    a = np.zeros(months)
    t = months - 1
    for y, change in zip(range(1, 6), [0.1, 0.2, 0.3, 5.0, 0.2]):  # one shock year
        a[t - 12 * y] = change
    assert model.seasonal_norm(a, t - 1, t) == pytest.approx(0.2)


def test_bma_weights():
    assert model.bma_weights([], ["a", "b"]) == {"a": 0.5, "b": 0.5}
    history = [{"log_density": {"a": -1.0, "b": -3.0}} for _ in range(5)]
    w = model.bma_weights(history, ["a", "b"])
    assert w["a"] > 0.99 and pytest.approx(1.0) == w["a"] + w["b"]


def test_national_model_finds_the_true_slope():
    rng = np.random.default_rng(1)
    months, counties = 12 * 8, 20
    national = np.cumsum(rng.normal(0, 0.2, months))
    county = 4.0 + 0.8 * national[None, :] + rng.normal(0, 0.02, (counties, months))
    m = months - 1
    county[:, m] = np.nan
    p = model.predictions(county, national, np.zeros(months), national, m, late=False)
    b, _ = p["national"][1]
    assert b == pytest.approx(0.8, abs=0.05)
    truth = 4.0 + 0.8 * national[m]
    assert np.abs(p["national"][0] - truth).max() < 0.15


def test_parse_vintages_keeps_missing_values():
    payload = {"observations": [
        {"date": "2025-10-01", "value": ".", "realtime_start": "2026-01-16", "realtime_end": "9999-12-31"},
        {"date": "2025-11-01", "value": "3.7", "realtime_start": "2026-02-06", "realtime_end": "9999-12-31"},
    ]}
    frame = fred.parse_vintages(payload, "VALOUD5URN")
    assert np.isnan(frame.loc[0, "value"]) and frame.loc[1, "value"] == 3.7


stored = pytest.mark.skipif(not (DATA / "summary.json").exists(), reason="no nowcast results yet")


@stored
def test_current_nowcast_covers_each_county():
    cur = pd.read_csv(DATA / "current.csv", dtype={"fips": str})
    series = pd.read_csv(DATA / "series.csv", dtype={"fips": str})
    assert set(cur["fips"]) == set(series["fips"])
    assert cur["month"].nunique() == 1
    assert (cur["lo90"] <= cur["bma"]).all() and (cur["bma"] <= cur["hi90"]).all()
    assert cur["bma"].between(0, 30).all()
    assert (cur["last_month"] < cur["month"]).all()


@stored
def test_bma_beats_the_naive_nowcast():
    s = json.loads((DATA / "summary.json").read_text(encoding="utf-8"))
    for horizon in ("early", "late"):
        o = s["overall"][horizon]
        assert o["bma"]["rmse"] < o["naive"]["rmse"]
        assert 0.85 <= o["coverage90"] <= 0.99
    assert s["overall"]["late"]["bma"]["rmse"] < s["overall"]["early"]["bma"]["rmse"]
