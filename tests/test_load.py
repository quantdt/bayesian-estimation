"""Tests of the data load. They use small inputs and no network."""

from __future__ import annotations

import math

import httpx
import pandas as pd
import pytest

from load import acs, inputs, irs, laus, qcew, saipe
from load.common import LoadError, number, request


def test_number_reads_api_codes_as_missing():
    assert number("72,481") == 72481.0
    assert number("-666666666") is None  # Census annotation
    assert number("-") is None  # BLS: no value
    assert number("") is None
    assert number(None) is None


def test_acs_parse_keeps_states_and_reads_annotations():
    rows = [
        ["NAME", "B19013_001E", "B19013_001M", "B01003_001E", "state", "county"],
        ["Autauga County, Alabama", "72481", "5640", "59000", "01", "001"],
        ["De Baca County, New Mexico", "-666666666", "-222222222", "1700", "35", "011"],
        ["Adjuntas Municipio, Puerto Rico", "21000", "3000", "17000", "72", "001"],
        ["Rich County, Virginia", "250001", "-333333333", "90000", "51", "999"],
    ]
    frame = acs.parse(rows)
    assert frame["fips"].tolist() == ["01001", "35011", "51999"]
    assert frame.loc[0, "county"] == "Autauga County"
    assert frame.loc[0, "state"] == "AL"
    assert math.isnan(frame.loc[1, "direct"])
    assert bool(frame.loc[2, "top_coded"]) is True


def test_saipe_parse_skips_state_rows():
    rows = [
        ["NAME", "SAEMHI_PT", "SAEMHI_MOE", "time", "state", "county"],
        ["Alabama", "62000", "500", "2024", "01", "000"],
        ["Autauga County", "78840", "7235", "2024", "01", "001"],
    ]
    frame = saipe.parse(rows, 2024)
    assert frame["fips"].tolist() == ["01001"]
    assert frame.loc[0, "saipe"] == 78840.0


def test_laus_series_id_and_annual_average_only():
    assert laus.series_id("51059") == "LAUCN510590000000003"
    with pytest.raises(ValueError):
        laus.series_id("5105")
    payload = {
        "status": "REQUEST_SUCCEEDED",
        "message": ["Series does not exist for Series LAUCN150050000000003"],
        "Results": {"series": [{"seriesID": "LAUCN510590000000003", "data": [
            {"year": "2024", "period": "M13", "value": "2.6"},
            {"year": "2024", "period": "M12", "value": "2.4"},
            {"year": "2023", "period": "M13", "value": "-"},
        ]}]},
    }
    rows, messages = laus.parse(payload)
    assert rows == [{"fips": "51059", "year": 2024, "unemployment_rate": 2.6}]
    assert len(messages) == 1


def test_laus_failed_request_raises():
    with pytest.raises(LoadError):
        laus.parse({"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold"]})


def test_laus_batches_of_fifty():
    assert [len(b) for b in laus.batches([str(i) for i in range(120)])] == [50, 50, 20]


def test_qcew_parse_county_totals_only():
    text = (
        "area_fips,own_code,industry_code,agglvl_code,disclosure_code,annual_avg_emplvl,total_annual_wages\n"
        "01001,0,10,70,,12383,629398983\n"
        "01001,5,10,71,,10000,500000000\n"
        "01003,0,10,70,N,0,0\n"
    )
    frame = qcew.parse(text, 2024)
    assert frame["fips"].tolist() == ["01001", "01003"]
    assert frame.loc[0, "avg_pay"] == pytest.approx(629398983 / 12383)
    assert math.isnan(frame.loc[1, "avg_pay"])


def test_irs_median_interpolates_inside_the_class():
    # 100 returns: 50 in classes 1-4 and 50 in class 5 ($50,000 to $75,000).
    counts = {1: 0, 2: 10, 3: 15, 4: 25, 5: 50, 6: 0, 7: 0, 8: 0}
    assert irs.median_from_classes(counts) == pytest.approx(50_000.0)
    counts = {1: 0, 2: 0, 3: 0, 4: 40, 5: 20, 6: 40, 7: 0, 8: 0}
    assert irs.median_from_classes(counts) == pytest.approx(50_000 + 10 / 20 * 25_000)
    assert irs.median_from_classes({8: 10}) is None  # open class
    assert irs.median_from_classes({}) is None


def test_request_errors_never_show_the_url():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="forbidden")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LoadError) as info:
        request(client, "GET", "https://api.example.gov/data?key=SECRET123", what="Test", attempts=1)
    assert "SECRET123" not in str(info.value)
    assert "api.example.gov" not in str(info.value)
    assert str(info.value) == "Test: HTTP 403"


def test_summarize_takes_period_means():
    acs_frame = pd.DataFrame([{
        "fips": "51059", "state_fips": "51", "state": "VA", "county": "Fairfax County",
        "direct": 150000.0, "direct_moe": 1645.0, "population": 1_150_000.0, "top_coded": False,
    }])
    saipe_frame = pd.DataFrame([
        {"fips": "51059", "year": 2023, "saipe": 100000.0, "saipe_moe": 1.0},
        {"fips": "51059", "year": 2024, "saipe": 400000.0, "saipe_moe": 2.0},
        {"fips": "51059", "year": 2019, "saipe": 1.0, "saipe_moe": 1.0},  # out of the period
    ])
    laus_frame = pd.DataFrame([{"fips": "51059", "year": y, "unemployment_rate": r}
                               for y, r in ((2022, 2.0), (2023, 4.0))])
    qcew_frame = pd.DataFrame([{"fips": "51059", "year": 2024, "employment": 575_000.0, "avg_pay": 90000.0}])
    irs_frame = pd.DataFrame([{"fips": "51059", "year": 2023, "median_agi": 80000.0, "returns": 1.0}])
    frame = inputs.summarize(acs_frame, saipe_frame, laus_frame, qcew_frame, irs_frame, 2024)
    row = frame.iloc[0]
    assert row["direct_se"] == pytest.approx(1000.0)
    assert row["unemployment_rate"] == pytest.approx(3.0)
    assert row["saipe_mean"] == pytest.approx(200000.0)  # geometric mean of 100k and 400k
    assert row["saipe_years"] == 2
    assert row["saipe_last"] == 400000.0
    assert row["emp_per_capita"] == pytest.approx(0.5)
    assert row["irs_years"] == 1
