"""Shared code for the data load.

The Census and BLS keys go in the request (in the query string or in the
body), so this module never prints, logs or saves a request URL. Errors name
the request with a short label instead.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx

try:  # Use the certificates of the operating system, where they are available.
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover - truststore is optional on CI
    pass

USER_AGENT = "bayesian-estimation/0.1 (+https://github.com/quantdt/bayesian-estimation)"
RETRY_STATUS = {429, 500, 502, 503, 504}

# 50 states and the District of Columbia. Puerto Rico (72) is out of scope,
# because SAIPE does not cover it.
STATES = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
}


class LoadError(RuntimeError):
    """A request or a check failed. The message never holds a URL."""


def api_key(name: str) -> str:
    """Return the key from the environment, or else from a local .env file."""
    value = os.environ.get(name, "").strip()
    if not value:
        env_file = Path(".env")
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                key, sep, raw = line.partition("=")
                if sep and key.strip() == name:
                    value = raw.strip().strip('"').strip("'")
    if not value:
        raise LoadError(f"{name} is not set. Set it in the environment or in .env.")
    return value


def http_client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(120.0),
        transport=httpx.HTTPTransport(retries=3),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    )


def request(
    client: httpx.Client, method: str, url: str, *, what: str, attempts: int = 4, **kwargs
) -> httpx.Response:
    """Send one request, with retries. Errors name `what`, never the URL."""
    error = f"{what}: no answer"
    for attempt in range(attempts):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            error = f"{what}: {type(exc).__name__}"
        else:
            if response.status_code == 200:
                return response
            error = f"{what}: HTTP {response.status_code}"
            if response.status_code not in RETRY_STATUS:
                raise LoadError(error)
        if attempt + 1 < attempts:
            time.sleep(5 * (attempt + 1))
    raise LoadError(error)


def number(raw: object) -> float | None:
    """Read a number from an API value. Census and BLS codes for 'no value' give None.

    Census uses large negative values (for example -666666666) as annotations.
    BLS uses '-' for a value that it does not have.
    """
    if raw is None:
        return None
    text = str(raw).strip().replace(",", "")
    if text in {"", "-", "(NA)", "N/A", "null"}:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value < 0:
        return None
    return value
