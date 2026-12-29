"""Real-time data: what a person knew on a given date.

An ALFRED row says that a series had a value for an observation month from
realtime_start to realtime_end. A snapshot on date d keeps the rows with
realtime_start <= d <= realtime_end, so it holds the data as they were on d.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BASE_YEAR = 2004  # month index 0 is January 2004


def month_index(dates: pd.Series) -> np.ndarray:
    d = pd.to_datetime(dates)
    return ((d.dt.year - BASE_YEAR) * 12 + d.dt.month - 1).to_numpy()


def month_label(index: int) -> str:
    return f"{BASE_YEAR + index // 12}-{index % 12 + 1:02d}"


def to_day(dates) -> np.ndarray:
    """Dates as integer days. 9999-12-31 (still current) becomes a large number."""
    s = pd.Series(dates).astype(str).str.replace("9999-12-31", "2262-04-01", regex=False)
    return pd.to_datetime(s).to_numpy().astype("datetime64[D]").astype(np.int64)


class Vintages:
    """All vintages of the monthly series, and of the weekly claims series as monthly means."""

    def __init__(self, table: pd.DataFrame, weekly: set[str]):
        self.weekly = weekly
        monthly = table[~table["series_id"].isin(weekly)]
        claims = table[table["series_id"].isin(weekly)]
        self.series = sorted(monthly["series_id"].unique())
        self.claims_series = sorted(claims["series_id"].unique())
        self.row = {s: i for i, s in enumerate(self.series)}
        self.claims_row = {s: i for i, s in enumerate(self.claims_series)}
        self._m = self._arrays(monthly, self.row)
        self._c = self._arrays(claims, self.claims_row)
        self.months = int(max(self._m["mi"].max(), self._c["mi"].max())) + 2

    @staticmethod
    def _arrays(frame: pd.DataFrame, rows: dict[str, int]) -> dict[str, np.ndarray]:
        return {
            "sid": frame["series_id"].map(rows).to_numpy(),
            "mi": month_index(frame["date"]),
            "val": frame["value"].to_numpy(dtype=float),
            "rs": to_day(frame["realtime_start"]),
            "re": to_day(frame["realtime_end"]),
        }

    def snapshot(self, day: int) -> tuple[np.ndarray, np.ndarray]:
        """Return (monthly values, monthly claims means) as known on `day`.

        Each is an array [series, month], with NaN where the value was not known.
        A monthly claims mean needs at least four weekly values in the month.
        """
        a = self._m
        keep = (a["rs"] <= day) & (day <= a["re"])
        values = np.full((len(self.series), self.months), np.nan)
        values[a["sid"][keep], a["mi"][keep]] = a["val"][keep]

        c = self._c
        keep = (c["rs"] <= day) & (day <= c["re"]) & np.isfinite(c["val"])
        sums = np.zeros((len(self.claims_series), self.months))
        counts = np.zeros_like(sums)
        np.add.at(sums, (c["sid"][keep], c["mi"][keep]), c["val"][keep])
        np.add.at(counts, (c["sid"][keep], c["mi"][keep]), 1)
        with np.errstate(invalid="ignore", divide="ignore"):
            claims = np.where(counts >= 4, sums / counts, np.nan)
        return values, claims

    def first_release(self, series_id: str) -> tuple[np.ndarray, np.ndarray]:
        """For each month: the day of the first published value, and that value."""
        a = self._m
        i = self.row[series_id]
        sel = (a["sid"] == i) & np.isfinite(a["val"])
        day = np.full(self.months, np.iinfo(np.int64).max)
        value = np.full(self.months, np.nan)
        order = np.argsort(a["rs"][sel])[::-1]  # the earliest row is written last
        mi, rs, val = a["mi"][sel][order], a["rs"][sel][order], a["val"][sel][order]
        day[mi] = rs
        value[mi] = val
        return day, value
