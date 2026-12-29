"""The nowcast models and their Bayesian model average.

The target is the rate of a county for month m, which BLS has not published
yet. L is the newest month with a county value on the nowcast date (usually
m-1). Each model predicts the change of the county rate from month L to
month m.

The county rates are not seasonally adjusted, so each model starts from the
seasonal norm: the median of the same change (from the calendar month of L
to the calendar month of m) in the last five years. A median of five years
is not sensitive to one year with a shock, such as April 2020.

- seasonal: c(m) = c(L) + the seasonal norm of the county.
- national: seasonal + b_n * (the change of the national rate from L to m,
            minus its own seasonal norm).
- claims:   the same, with the log of the state's monthly mean of weekly
            unemployment claims.
- state_rate: the same, with the state rate. Only on the late date, after BLS
            publishes the state rate for month m.

Each b comes from a least-squares fit (through the origin) on the data that
existed on the nowcast date: the one-month changes minus their seasonal
norms, for all counties of the state, over the last 60 months.

Bayesian model average (BMA): each model has a normal predictive
distribution. Its standard deviation is the root mean squared error of its
own real-time nowcasts in the last 36 months (before the nowcast date), or
the error of its fit before that. The weight of a model is proportional to
exp(sum over past months of forgetting^age * mean log predictive density).
This is dynamic model averaging with a forgetting factor (Raftery, Karny and
Ettler 2010).
"""

from __future__ import annotations

import warnings

import numpy as np

MODELS = ["seasonal", "national", "claims", "state_rate"]
NORM_YEARS = 5
TRAIN_MONTHS = 60
ERROR_MONTHS = 36
FORGETTING = 0.9
LOG_2PI = np.log(2 * np.pi)


def fit_slope(target: np.ndarray, regressor: np.ndarray) -> tuple[float, float]:
    """Least squares through the origin. Returns (slope, residual standard deviation)."""
    ok = np.isfinite(target) & np.isfinite(regressor)
    if ok.sum() < 30 or not np.any(regressor[ok] != 0):
        return 0.0, float(np.nanstd(target)) if np.isfinite(target).any() else 1.0
    t, r = target[ok], regressor[ok]
    b = float((t * r).sum() / (r * r).sum())
    return b, float(np.sqrt(np.mean((t - b * r) ** 2)))


def fill_single_gaps(values: np.ndarray, upto: int) -> np.ndarray:
    """Fill a one-month gap (NaN between two known months) before month `upto`.

    BLS has no data for October 2025. The models use a filled value only as a
    lag or in a seasonal norm, never as a target or as a published value.
    """
    out = np.array(values, dtype=float, copy=True)
    for t in range(1, min(upto, out.shape[-1] - 1)):
        gap = ~np.isfinite(out[..., t]) & np.isfinite(out[..., t - 1]) & np.isfinite(out[..., t + 1])
        out[..., t] = np.where(gap, (out[..., t - 1] + out[..., t + 1]) / 2, out[..., t])
    return out


def seasonal_norm(values: np.ndarray, start: int, end: int) -> np.ndarray:
    """Median over the last five years of values[end - 12y] - values[start - 12y]."""
    diffs = [values[..., end - 12 * y] - values[..., start - 12 * y]
             for y in range(1, NORM_YEARS + 1) if start - 12 * y >= 0]
    if not diffs:
        return np.full(values.shape[:-1], np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # a column with no values gives NaN
        return np.nanmedian(np.stack(diffs), axis=0)


def training_pairs(county: np.ndarray, driver: np.ndarray, last: int) -> tuple[np.ndarray, np.ndarray]:
    """One-month changes minus their seasonal norms, for months last-59 to last.

    county: [counties, months]; driver: [months] (one state or national series).
    """
    z, r = [], []
    for t in range(max(last - TRAIN_MONTHS + 1, 13), last + 1):
        zc = county[:, t] - county[:, t - 1] - seasonal_norm(county, t - 1, t)
        rd = driver[t] - driver[t - 1] - seasonal_norm(driver, t - 1, t)
        z.append(zc)
        r.append(np.full(county.shape[0], rd))
    if not z:
        return np.array([]), np.array([])
    return np.concatenate(z), np.concatenate(r)


def predictions(county: np.ndarray, national: np.ndarray, claims_log: np.ndarray,
                state: np.ndarray, m: int, late: bool) -> dict:
    """Point nowcasts (levels) of each model for the counties of one state, for month m.

    county: [counties, months]; national, claims_log, state: [months].
    Returns {"last": L per county, model: (nowcast, (b, fit sd))}.
    """
    n = county.shape[0]
    county = fill_single_gaps(county, m)
    national, claims_log, state = (fill_single_gaps(a, m) for a in (national, claims_log, state))
    known = np.isfinite(county[:, : m + 1])
    last = np.where(known.any(axis=1), m - np.argmax(known[:, ::-1], axis=1), -1)
    out = {"last": last}
    lmax = int(last.max())
    level = np.array([county[i, L] if L >= 0 else np.nan for i, L in enumerate(last)])
    norm = np.full(n, np.nan)
    for L in np.unique(last[last >= 0]):
        rows = last == L
        norm[rows] = seasonal_norm(county[rows], int(L), m)
    seasonal = level + norm

    def surprise(series: np.ndarray) -> np.ndarray:
        return np.array([series[m] - series[L] - seasonal_norm(series, int(L), m) if L >= 0 else np.nan
                         for L in last])

    z, _ = training_pairs(county[:, : lmax + 1], national, lmax)
    out["seasonal"] = (seasonal, (0.0, float(np.nanstd(z)) if np.isfinite(z).any() else 1.0))
    drivers = {"national": national, "claims": claims_log}
    if late:
        drivers["state_rate"] = state
    for name, series in drivers.items():
        b, sd = fit_slope(*training_pairs(county[:, : lmax + 1], series, lmax))
        out[name] = (seasonal + b * surprise(series), (b, sd))
    return out


def log_density(y: np.ndarray, mean: np.ndarray, sd: float) -> float:
    ok = np.isfinite(y) & np.isfinite(mean)
    if not ok.any():
        return np.nan
    e = (y[ok] - mean[ok]) / sd
    return float(np.mean(-0.5 * (LOG_2PI + e * e) - np.log(sd)))


def bma_weights(history: list[dict], available: list[str]) -> dict[str, float]:
    """Weights from the discounted log scores of the resolved months (oldest first)."""
    score = {k: 0.0 for k in available}
    n = len(history)
    for age, h in enumerate(reversed(history)):
        f = FORGETTING ** age
        for k in available:
            lp = h["log_density"].get(k)
            if lp is not None and np.isfinite(lp):
                score[k] += f * lp
    if n == 0:
        return {k: 1.0 / len(available) for k in available}
    top = max(score.values())
    w = {k: np.exp(v - top) for k, v in score.items()}
    total = sum(w.values())
    return {k: v / total for k, v in w.items()}
