"""QCEW annual averages of employment and pay, for each county.

The QCEW open data files need no key. One file for each year holds all
counties for industry 10 (all industries). The county total is the row with
agglvl_code 70 and own_code 0 (all ownerships).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable

import httpx
import pandas as pd

from load.common import number, request

QCEW_URL = "https://data.bls.gov/cew/data/api/{year}/a/industry/10.csv"
COUNTY_TOTAL = {"agglvl_code": "70", "own_code": "0"}


def parse(text: str, year: int) -> pd.DataFrame:
    records = []
    for row in csv.DictReader(io.StringIO(text)):
        if any(row.get(k) != v for k, v in COUNTY_TOTAL.items()):
            continue
        employment = number(row.get("annual_avg_emplvl"))
        wages = number(row.get("total_annual_wages"))
        # Disclosure code "N" means that BLS does not show the values.
        if row.get("disclosure_code") == "N" or not employment or wages is None:
            employment = wages = None
        records.append(
            {
                "fips": row["area_fips"],
                "year": year,
                "employment": employment,
                "avg_pay": (wages / employment) if employment else None,
            }
        )
    return pd.DataFrame.from_records(records, columns=["fips", "year", "employment", "avg_pay"])


def fetch(client: httpx.Client, years: Iterable[int]) -> pd.DataFrame:
    frames = []
    for year in years:
        response = request(client, "GET", QCEW_URL.format(year=year), what=f"QCEW {year}")
        frames.append(parse(response.text, year))
    return pd.concat(frames, ignore_index=True)
