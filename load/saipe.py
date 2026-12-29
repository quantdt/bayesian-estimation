"""SAIPE model-based estimates of median household income, for each county.

SAIPE (Small Area Income and Poverty Estimates) is the Census Bureau's own
small-area model. It combines the ACS 1-year values with administrative
records. This showcase uses it only as an independent check, never as an
input to its models.
"""

from __future__ import annotations

from collections.abc import Iterable

import httpx
import pandas as pd

from load.common import STATES, LoadError, number, request

SAIPE_URL = "https://api.census.gov/data/timeseries/poverty/saipe"
VARIABLES = ["NAME", "SAEMHI_PT", "SAEMHI_MOE"]


def parse(rows: list[list[str]], year: int) -> pd.DataFrame:
    header, *body = rows
    col = {name: header.index(name) for name in VARIABLES + ["state", "county"]}
    records = []
    for row in body:
        state = row[col["state"]]
        if state not in STATES or row[col["county"]] == "000":
            continue
        records.append(
            {
                "fips": state + row[col["county"]],
                "year": year,
                "saipe": number(row[col["SAEMHI_PT"]]),
                "saipe_moe": number(row[col["SAEMHI_MOE"]]),
            }
        )
    return pd.DataFrame.from_records(records)


def fetch(client: httpx.Client, key: str, years: Iterable[int]) -> pd.DataFrame:
    frames = []
    for year in years:
        response = request(
            client, "GET", SAIPE_URL, what=f"SAIPE {year}",
            params={"get": ",".join(VARIABLES), "for": "county:*", "time": str(year), "key": key},
        )
        if not response.headers.get("content-type", "").startswith("application/json"):
            raise LoadError(f"SAIPE {year}: the answer is not JSON. Check CENSUS_API_KEY.")
        frames.append(parse(response.json(), year))
    return pd.concat(frames, ignore_index=True)
