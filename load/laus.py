"""LAUS annual average unemployment rates, for each county (BLS API v2)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import httpx
import pandas as pd

from load.common import LoadError, number, request

API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
BATCH = 50  # The most series that one request can ask for.
ANNUAL_AVERAGE = "M13"


def series_id(fips: str) -> str:
    """The LAUS series of the unemployment rate (measure 03) of one county."""
    if len(fips) != 5 or not fips.isdigit():
        raise ValueError(f"county FIPS must be five digits, got {fips!r}")
    return f"LAUCN{fips}0000000003"


def batches(items: Sequence[str], size: int = BATCH) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield list(items[start : start + size])


def parse(payload: dict) -> tuple[list[dict], list[str]]:
    """Return the annual averages, and the messages for series that BLS does not have."""
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise LoadError(f"LAUS: {payload.get('status')}: {'; '.join(payload.get('message') or [])}")
    rows = []
    for series in payload.get("Results", {}).get("series", []):
        fips = series.get("seriesID", "")[5:10]
        for obs in series.get("data", []):
            if obs.get("period") != ANNUAL_AVERAGE:
                continue
            value = number(obs.get("value"))
            if value is not None:
                rows.append({"fips": fips, "year": int(obs["year"]), "unemployment_rate": value})
    return rows, list(payload.get("message") or [])


def fetch(
    client: httpx.Client, key: str, fips: Sequence[str], start_year: int, end_year: int
) -> tuple[pd.DataFrame, list[str]]:
    ids = [series_id(f) for f in fips]
    rows: list[dict] = []
    messages: list[str] = []
    for number_of_batch, batch in enumerate(batches(ids), start=1):
        response = request(
            client, "POST", API_URL, what=f"LAUS batch {number_of_batch}",
            json={
                "seriesid": batch,
                "startyear": str(start_year),
                "endyear": str(end_year),
                "annualaverage": True,
                "registrationkey": key,
            },
        )
        batch_rows, batch_messages = parse(response.json())
        rows.extend(batch_rows)
        messages.extend(batch_messages)
    return pd.DataFrame.from_records(rows, columns=["fips", "year", "unemployment_rate"]), messages
