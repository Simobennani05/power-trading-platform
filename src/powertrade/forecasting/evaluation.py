r"""Forecast accuracy metrics and the Diebold-Mariano test.

Definitions (n hours, actual y, forecast f, reference r = naive value known
at the origin):

* MAE  = mean |y - f|
* RMSE = sqrt(mean (y - f)^2)
* sMAPE = mean 2|y - f| / (|y| + |f|), in %; hours with |y| + |f| = 0 are skipped
* MAPE = mean |y - f| / |y| in %, **only** over hours with |y| >= threshold,
  because it explodes near zero and is meaningless for negative prices
* Directional accuracy = share of hours where sign(f - r) = sign(y - r),
  over hours where the actual change is non-zero (NaN for a forecast that
  always equals r, such as persistence)
* rMAE = MAE / MAE(seasonal naive) on the same hours

Diebold-Mariano: loss differential d_t = |e1_t| - |e2_t| is averaged per
local day (24 strongly correlated hours form one observation), then a
two-sided test with Newey-West variance and the Harvey-Leybourne-Newbold
small-sample correction. A negative statistic means model 1 is more accurate.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from powertrade.data.timeutils import BERLIN


def point_metrics(
    actual: np.ndarray | pd.Series,
    forecast: np.ndarray | pd.Series,
    reference: np.ndarray | pd.Series | None = None,
    mape_min_abs: float = 10.0,
) -> dict[str, float]:
    """All point metrics for one forecast series (NaN pairs are ignored)."""
    y = np.asarray(actual, dtype="float64")
    f = np.asarray(forecast, dtype="float64")
    ok = ~(np.isnan(y) | np.isnan(f))
    y, f = y[ok], f[ok]
    err = y - f
    out: dict[str, float] = {"n": float(len(y))}
    if len(y) == 0:
        return {
            **out,
            "mae": np.nan,
            "rmse": np.nan,
            "smape_pct": np.nan,
            "mape_pct": np.nan,
            "mape_n": 0.0,
            "directional_accuracy": np.nan,
            "bias": np.nan,
        }
    out["mae"] = float(np.mean(np.abs(err)))
    out["rmse"] = float(np.sqrt(np.mean(err**2)))
    out["bias"] = float(np.mean(f - y))
    denom = np.abs(y) + np.abs(f)
    sm = denom > 0
    out["smape_pct"] = float(100 * np.mean(2 * np.abs(err[sm]) / denom[sm])) if sm.any() else np.nan
    mp = np.abs(y) >= mape_min_abs
    out["mape_pct"] = float(100 * np.mean(np.abs(err[mp]) / np.abs(y[mp]))) if mp.any() else np.nan
    out["mape_n"] = float(mp.sum())
    if reference is not None:
        r = np.asarray(reference, dtype="float64")[ok]
        dy, df = np.sign(y - r), np.sign(f - r)
        moved = (dy != 0) & ~np.isnan(r)
        # A forecast that never departs from the reference (e.g. persistence)
        # has no directional view: report NaN rather than 0.
        has_view = bool(np.any(df[moved] != 0))
        out["directional_accuracy"] = (
            float(np.mean(dy[moved] == df[moved])) if moved.any() and has_view else np.nan
        )
    else:
        out["directional_accuracy"] = np.nan
    return out


def diebold_mariano(
    actual: pd.Series,
    forecast_1: pd.Series,
    forecast_2: pd.Series,
    tz: str = BERLIN,
    max_lag: int = 7,
) -> tuple[float, float, int]:
    """DM test on absolute errors aggregated to local days.

    Returns:
        (statistic, two-sided p-value, number of days)
    """
    frame = pd.DataFrame({"y": actual, "f1": forecast_1, "f2": forecast_2}).dropna()
    d = (frame["y"] - frame["f1"]).abs() - (frame["y"] - frame["f2"]).abs()
    days = pd.DatetimeIndex(frame.index).tz_convert(tz).date
    daily = d.groupby(days).mean().to_numpy()
    n = len(daily)
    if n < 10:
        return np.nan, np.nan, n
    mean = daily.mean()
    centred = daily - mean
    lag = min(max_lag, n - 1)
    gamma0 = float(np.dot(centred, centred) / n)
    var = gamma0
    for k in range(1, lag + 1):
        gk = float(np.dot(centred[k:], centred[:-k]) / n)
        var += 2 * (1 - k / (lag + 1)) * gk
    if var <= 0:
        return np.nan, np.nan, n
    dm = mean / np.sqrt(var / n)
    h = 1
    hln = np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    stat = float(dm * hln)
    p = float(2 * stats.t.sf(abs(stat), df=n - 1))
    return stat, p, n


def metrics_table(
    predictions: pd.DataFrame,
    models: list[str],
    *,
    period_col: str = "period",
    baseline: str = "seasonal_naive",
    mape_min_abs: float = 10.0,
) -> pd.DataFrame:
    """Metrics per (period, model) from a predictions frame.

    ``predictions`` holds columns ``actual``, ``reference``, ``period`` and one
    column per model with that model's forecast.
    """
    rows = []
    for period, part in predictions.groupby(period_col):
        base_mae = np.nan
        if baseline in part:
            base_mae = point_metrics(part["actual"], part[baseline])["mae"]
        for model in models:
            m = point_metrics(part["actual"], part[model], part["reference"], mape_min_abs)
            m["rmae_vs_" + baseline] = m["mae"] / base_mae if base_mae else np.nan
            rows.append({"period": period, "model": model, **m})
    return pd.DataFrame(rows)


def monthly_mae(predictions: pd.DataFrame, models: list[str], tz: str = BERLIN) -> pd.DataFrame:
    """MAE per local calendar month and model (for drift monitoring)."""
    month = pd.DatetimeIndex(predictions.index).tz_convert(tz).strftime("%Y-%m")
    out = {}
    for model in models:
        out[model] = (predictions["actual"] - predictions[model]).abs().groupby(month).mean()
    frame = pd.DataFrame(out)
    frame.index.name = "month"
    return frame


def dm_table(predictions: pd.DataFrame, models: list[str], tz: str = BERLIN) -> pd.DataFrame:
    """Pairwise DM tests (row model vs column model) on one period."""
    rows = []
    for a in models:
        for b in models:
            if a == b:
                continue
            stat, p, n = diebold_mariano(predictions["actual"], predictions[a], predictions[b], tz)
            rows.append({"model_1": a, "model_2": b, "dm_stat": stat, "p_value": p, "n_days": n})
    return pd.DataFrame(rows)
