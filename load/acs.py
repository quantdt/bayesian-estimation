"""ACS 5-year direct estimates of median household income, for each county.

Table B19013 gives the median household income and its margin of error at
the 90 percent level. Table B01003 gives the total population. The Census
Bureau controls the county population of the ACS to its population
estimates, so the population has no sampling error at the county level.
"""

from __future__ import annotations

import httpx
import pandas as pd

from load.common import STATES, LoadError, number, request

ACS_URL = "https://api.census.gov/data/{year}/acs/acs5"
VARIABLES = ["NAME", "B19013_001E", "B19013_001M", "B01003_001E"]
# The ACS shows "250,000+" as 250001. A county value at this cap is a lower bound.
TOP_CODE = 250001.0


def parse(rows: list[list[str]]) -> pd.DataFrame:
    """Turn the JSON rows of one ACS answer into one row for each county."""
    header, *body = rows
    col = {name: header.index(name) for name in VARIABLES + ["state", "county"]}
    records = []
    for row in body:
        state = row[col["state"]]
        if state not in STATES:
            continue
        name = row[col["NAME"]]
        county, _, _ = name.rpartition(", ")
        direct = number(row[col["B19013_001E"]])
        records.append(
            {
                "fips": state + row[col["county"]],
                "state_fips": state,
                "state": STATES[state],
                "county": county or name,
                "direct": direct,
                "direct_moe": number(row[col["B19013_001M"]]),
                "population": number(row[col["B01003_001E"]]),
                "top_coded": direct is not None and direct >= TOP_CODE,
            }
        )
    frame = pd.DataFrame.from_records(records).sort_values("fips", ignore_index=True)
    if frame["fips"].duplicated().any():
        raise LoadError("ACS: a county is in the answer two times")
    return frame


def fetch(client: httpx.Client, key: str, year: int) -> pd.DataFrame:
    response = request(
        client, "GET", ACS_URL.format(year=year), what=f"ACS 5-year {year}",
        params={"get": ",".join(VARIABLES), "for": "county:*", "key": key},
    )
    # The Census API answers with an HTML page when the key is not correct.
    if not response.headers.get("content-type", "").startswith("application/json"):
        raise LoadError(f"ACS 5-year {year}: the answer is not JSON. Check CENSUS_API_KEY.")
    return parse(response.json())


def newest_year(client: httpx.Client, key: str, first_try: int, oldest: int = 2020) -> int:
    """Return the newest year that has ACS 5-year county data."""
    for year in range(first_try, oldest - 1, -1):
        try:
            response = request(
                client, "GET", ACS_URL.format(year=year), what=f"ACS 5-year {year}",
                attempts=1,
                params={"get": "NAME", "for": "state:11", "key": key},
            )
        except LoadError:
            continue
        if response.headers.get("content-type", "").startswith("application/json"):
            return year
    raise LoadError("ACS 5-year: no year found")
