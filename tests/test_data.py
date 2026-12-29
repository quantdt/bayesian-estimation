"""Checks of the stored results in data/. The site publishes these files.

The checks stop a commit or a deploy of results that are not complete or
not correct. They use no network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

DATA = Path(__file__).resolve().parent.parent / "data"
pytestmark = pytest.mark.skipif(not (DATA / "estimates.csv").exists(), reason="no model results yet")


@pytest.fixture(scope="module")
def est() -> pd.DataFrame:
    return pd.read_csv(DATA / "estimates.csv", dtype={"fips": str, "state_fips": str})


@pytest.fixture(scope="module")
def model() -> dict:
    return json.loads((DATA / "model.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def check() -> dict:
    return json.loads((DATA / "check.json").read_text(encoding="utf-8"))


def test_one_row_for_each_county(est):
    assert 3100 <= len(est) <= 3200
    assert est["fips"].is_unique
    assert est["fips"].str.fullmatch(r"\d{5}").all()
    assert est["state"].nunique() == 51


def test_each_county_has_both_estimates(est):
    for col in ("fh", "fh_cv", "hb", "hb_lo90", "hb_hi90", "hb_cv"):
        assert est[col].notna().all(), col
    assert est["hb"].between(15_000, 300_000).all()
    assert est["fh"].between(15_000, 300_000).all()


def test_intervals_hold_the_estimates(est):
    assert (est["hb_lo90"] <= est["hb"]).all()
    assert (est["hb"] <= est["hb_hi90"]).all()


def test_synthetic_counties_have_no_direct_estimate(est):
    synthetic = est["synthetic"].astype(str).str.upper().eq("TRUE")
    assert est.loc[synthetic, "direct"].isna().all()
    assert est.loc[~synthetic, "direct"].notna().all()
    assert (est.loc[synthetic, "fh_gamma"] == 0).all()


def test_the_two_models_agree(est):
    # The two models are close, but not equal: the Bayes model has state
    # effects. In 2020-2024 they differ most in small Alaska boroughs (up to
    # 17 percent), because the state effect of Alaska is large.
    ratio = est["hb"] / est["fh"]
    assert 0.99 < ratio.median() < 1.01
    assert ratio.between(0.9, 1.1).mean() > 0.99
    assert ratio.between(0.7, 1.4).all()


def test_models_are_more_precise_than_the_acs(check):
    o = check["overall"]
    assert o["median_cv_hb"] < o["median_cv_direct"]
    assert o["median_cv_fh"] < o["median_cv_direct"]
    assert o["cv_over_10_hb"] < o["cv_over_10_direct"]


def test_models_are_nearer_to_saipe_in_small_counties(check):
    small = next(g for g in check["by_size"] if g["group"] == "Under 10,000")
    assert small["saipe_gap_hb"] < small["saipe_gap_direct"]
    assert small["saipe_gap_fh"] < small["saipe_gap_direct"]


def test_sampler_converged(model):
    assert model["hb"]["max_rhat"] < 1.05
    assert model["hb"]["divergent"] <= 0.01 * model["hb"]["draws"]
