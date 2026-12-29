"""IRS Statistics of Income (SOI) county data: the median adjusted gross income.

The SOI county files need no key. Each file gives, for each county, the
number of tax returns (N1) in eight classes of adjusted gross income (AGI).
The median AGI comes from a linear interpolation inside the class that holds
the middle return. The Census Bureau's SAIPE model also uses IRS data.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable

import httpx
import pandas as pd

from load.common import STATES, number, request

IRS_URL = "https://www.irs.gov/pub/irs-soi/{yy:02d}incyallagi.csv"
# Lower and upper limits of the AGI classes (agi_stub 1 to 8), in dollars.
# Class 1 is "under $1" and class 8 is "$200,000 or more".
CLASSES = {
    1: (None, 1.0), 2: (1.0, 10_000.0), 3: (10_000.0, 25_000.0), 4: (25_000.0, 50_000.0),
    5: (50_000.0, 75_000.0), 6: (75_000.0, 100_000.0), 7: (100_000.0, 200_000.0), 8: (200_000.0, None),
}


def median_from_classes(counts: dict[int, float]) -> float | None:
    """Interpolate the median from the number of returns in each AGI class."""
    total = sum(counts.values())
    if total <= 0:
        return None
    half, below = total / 2.0, 0.0
    for stub in sorted(counts):
        n = counts[stub]
        if n > 0 and below + n >= half:
            low, high = CLASSES[stub]
            if low is None or high is None:
                return None  # The middle return is in an open class.
            return low + (half - below) / n * (high - low)
        below += n
    return None


def parse(text: str, year: int) -> pd.DataFrame:
    counts: dict[str, dict[int, float]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        state = (row.get("STATEFIPS") or "").zfill(2)
        county = (row.get("COUNTYFIPS") or "").zfill(3)
        if state not in STATES or county == "000":
            continue
        stub = int(row["agi_stub"])
        returns = number(row.get("N1")) or 0.0
        counts.setdefault(state + county, {})[stub] = returns
    records = [
        {"fips": fips, "year": year, "median_agi": median_from_classes(c), "returns": sum(c.values())}
        for fips, c in counts.items()
    ]
    return pd.DataFrame.from_records(records, columns=["fips", "year", "median_agi", "returns"])


def fetch(client: httpx.Client, years: Iterable[int]) -> pd.DataFrame:
    """Download the years that IRS has published. A year that is not out yet is skipped."""
    frames = []
    for year in years:
        try:
            response = request(client, "GET", IRS_URL.format(yy=year % 100), what=f"IRS SOI {year}", attempts=2)
        except Exception as exc:  # noqa: BLE001 - a missing new year is normal
            if "HTTP 404" in str(exc):
                continue
            raise
        if not response.text.startswith("STATEFIPS"):
            continue  # IRS sends a web page, not a file, for a year that is not out yet.
        frames.append(parse(response.text, year))
    return pd.concat(frames, ignore_index=True)
