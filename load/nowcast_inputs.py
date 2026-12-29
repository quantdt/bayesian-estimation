"""Load the real-time inputs of the unemployment nowcast (part B).

    python -m load.nowcast_inputs --out data/nowcast

Writes:
- series.csv: the 158 counties of Virginia, Maryland and the District of
  Columbia, with their FRED series.
- vintages.csv.gz: all ALFRED vintages of the county rates, the state
  rates, the national rate and the weekly state unemployment claims.
- inputs.json: the date of the load and the counts.

All rates are not seasonally adjusted (NSA), because BLS publishes the
county rates only without seasonal adjustment.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from load import fred
from load.common import LoadError, api_key, http_client

STATES = {"11": "DC", "24": "MD", "51": "VA"}
# Series that are the same for each county of a state, and the national rate.
STATE_RATE = {"DC": "DCURN", "MD": "MDURN", "VA": "VAURN"}
STATE_CLAIMS = {"DC": "DCICLAIMS", "MD": "MDICLAIMS", "VA": "VAICLAIMS"}
NATIONAL_RATE = "UNRATENSA"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="data/nowcast", type=Path)
    args = parser.parse_args(argv)

    key = api_key("FRED_API_KEY")
    with http_client() as client:
        counties = fred.county_series(client, key, STATES)
        counties["state"] = counties["fips"].str[:2].map(STATES)
        if not 150 <= len(counties) <= 165:
            raise LoadError(f"GeoFRED: {len(counties)} counties; expected 158")
        others = sorted(set(STATE_RATE.values()) | set(STATE_CLAIMS.values()) | {NATIONAL_RATE})
        print(f"Counties: {len(counties)}. Other series: {len(others)}")
        table = fred.vintages(client, key, list(counties["series_id"]) + others)

    if table["series_id"].nunique() != len(counties) + len(others):
        raise LoadError("ALFRED: a series has no vintages")
    args.out.mkdir(parents=True, exist_ok=True)
    counties["state_rate"] = counties["state"].map(STATE_RATE)
    counties["state_claims"] = counties["state"].map(STATE_CLAIMS)
    counties.to_csv(args.out / "series.csv", index=False)
    table.to_csv(args.out / "vintages.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    meta = {
        "counties": int(len(counties)),
        "series": int(table["series_id"].nunique()),
        "rows": int(len(table)),
        "newest_vintage": str(table["realtime_start"].max()),
        "national_rate": NATIONAL_RATE,
        "loaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (args.out / "inputs.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
