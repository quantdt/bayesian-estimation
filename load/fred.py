"""FRED and ALFRED: the real-time data of the unemployment nowcast (part B).

ALFRED keeps each vintage of a series: the values as they were on each
past date. One request with a real-time period from 2007 to 9999-12-31
gives all vintages of a series. Each row has the date of the observation,
the value, and the period (realtime_start to realtime_end) in which the
value was the current value.

The key goes in the query string as api_key, so this module never prints,
logs or saves a request URL (see load.common).
"""

from __future__ import annotations

import time
from collections.abc import Iterable

import httpx
import pandas as pd

from load.common import LoadError, number, request

FRED_URL = "https://api.stlouisfed.org/"
# FRED allows 120 requests each minute.
PAUSE_SECONDS = 0.6
REALTIME_START = "2007-01-01"
OBSERVATION_START = "2004-01-01"


def _get(client: httpx.Client, key: str, path: str, what: str, **params) -> dict:
    response = request(client, "GET", FRED_URL + path, what=what,
                       params={**params, "api_key": key, "file_type": "json"})
    time.sleep(PAUSE_SECONDS)
    return response.json()


def county_series(client: httpx.Client, key: str, states: Iterable[str],
                  example: str = "VALOUD5URN", date: str | None = None) -> pd.DataFrame:
    """Map each county of the states (FIPS codes) to its FRED unemployment-rate series.

    GeoFRED gives all counties of the series group of `example` in one answer.
    """
    params = {"series_id": example}
    if date:
        params["date"] = date
    payload = _get(client, key, "geofred/series/data", "GeoFRED county series", **params)
    data = payload.get("meta", {}).get("data", {})
    if not data:
        raise LoadError("GeoFRED: the answer has no data")
    rows = next(iter(data.values()))
    states = set(states)
    records = [
        {"fips": str(r["code"]).zfill(5), "region": r["region"], "series_id": r["series_id"]}
        for r in rows if str(r["code"]).zfill(5)[:2] in states
    ]
    frame = pd.DataFrame.from_records(records).sort_values("fips", ignore_index=True)
    if frame["fips"].duplicated().any():
        raise LoadError("GeoFRED: a county has two series")
    return frame


def parse_vintages(payload: dict, series_id: str) -> pd.DataFrame:
    """One row for each value and its real-time period. '.' (no value) is kept as NaN."""
    rows = [
        {
            "series_id": series_id,
            "date": obs["date"],
            "value": number(obs.get("value")),
            "realtime_start": obs["realtime_start"],
            "realtime_end": obs["realtime_end"],
        }
        for obs in payload.get("observations", [])
    ]
    return pd.DataFrame.from_records(
        rows, columns=["series_id", "date", "value", "realtime_start", "realtime_end"])


def vintages(client: httpx.Client, key: str, series_ids: Iterable[str]) -> pd.DataFrame:
    frames = []
    for series_id in series_ids:
        payload = _get(
            client, key, "fred/series/observations", f"ALFRED {series_id}",
            series_id=series_id, realtime_start=REALTIME_START, realtime_end="9999-12-31",
            observation_start=OBSERVATION_START,
        )
        frames.append(parse_vintages(payload, series_id))
    return pd.concat(frames, ignore_index=True)
