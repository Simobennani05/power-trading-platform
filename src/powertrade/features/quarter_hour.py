"""Feature table for the 15-minute intra-hour price shape (origin D-1 12:00).

From 2025-10-01 the day-ahead auction clears 96 quarter-hour products a day.
The 15-minute forecast is split in two:

* the **hourly level**: the mean of the four quarter-hours, forecast by the
  hourly day-ahead model trained on the long hourly history;
* the **shape**: each quarter-hour's deviation from its hourly mean,
  ``dev = p_q - mean_hour(p)``, learned from the 15-minute regime only.

This module builds the shape table. As in
:mod:`powertrade.features.feature_engineering`, every feature records the
series it came from and the latest timestamp used per row, and the table is
checked against the publication rules before it is returned.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from powertrade.config.models import PlatformConfig
from powertrade.data.availability import day_ahead_decision_time
from powertrade.features.calendar import calendar_features
from powertrade.features.feature_engineering import (
    PRICE,
    FeatureSource,
    FeatureTable,
    _complete_rows,
    _day_end_ts,
    _shift_days,
    assert_no_leakage,
)
from powertrade.features.feature_engineering import (
    _lookup as _hour_lookup,
)

SLOTS_PER_DAY = 96


def local_slots(index: pd.DatetimeIndex, tz: str) -> tuple[pd.Index, np.ndarray, np.ndarray]:
    """Local delivery day, slot of the day (0..95) and quarter of the hour (0..3)."""
    local = index.tz_convert(tz)
    quarter = np.asarray(local.minute // 15)
    return pd.Index(local.date), np.asarray(local.hour) * 4 + quarter, quarter


def hourly_mean(series: pd.Series) -> pd.Series:
    """Mean of the four quarter-hours of each delivery hour; NaN unless all four exist."""
    key = pd.DatetimeIndex(series.index).floor("h")
    grouped = series.groupby(key)
    mean = grouped.transform("mean")
    count = grouped.transform("count")
    return mean.where(count == 4)


def deviation_from_hour(series: pd.Series) -> pd.Series:
    """``x_q - mean_hour(x)`` per quarter-hour (the intra-hour shape)."""
    return series - hourly_mean(series)


def _slot_matrix(values: pd.Series, days: pd.Index, slots: np.ndarray) -> pd.DataFrame:
    """Local day x slot matrix on a gap-free daily index (repeated autumn slots averaged)."""
    frame = pd.DataFrame({"day": days, "slot": slots, "v": values.to_numpy()})
    mat = frame.pivot_table(index="day", columns="slot", values="v", aggfunc="mean")
    if len(mat):
        full = [
            mat.index.min() + dt.timedelta(days=i)
            for i in range((mat.index.max() - mat.index.min()).days + 1)
        ]
        mat = mat.reindex(full)
    return mat.reindex(columns=range(SLOTS_PER_DAY))


def _lookup(
    matrix: pd.DataFrame, days: pd.Index, cols: np.ndarray, tz: str | None = None, per_hour: int = 4
) -> np.ndarray:
    """Day x slot lookup; see :func:`feature_engineering._lookup` for the spring DST gap."""
    return _hour_lookup(matrix, days, cols, tz, per_hour)


def _within_day_gradient(matrix: pd.DataFrame) -> pd.DataFrame:
    """Central difference across the columns of each day (one-sided at the edges)."""
    values = matrix.to_numpy(dtype="float64")
    grad = np.full_like(values, np.nan)
    if values.shape[1] >= 2:
        grad = np.gradient(values, axis=1)
    return pd.DataFrame(grad, index=matrix.index, columns=matrix.columns)


def build_shape_table(
    qh: pd.DataFrame,
    cfg: PlatformConfig,
    *,
    regime_start: dt.date | None = None,
    task: str = "day_ahead_qh_shape",
) -> FeatureTable:
    """Intra-hour shape table: target ``dev`` per quarter-hour of the 15-minute regime.

    Args:
        qh: 15-minute market data on a UTC grid (``price_da`` required;
            ``load_forecast`` and ``residual_load`` used when present).
        cfg: platform config (availability rules, time zone, regime start).
        regime_start: first delivery day with 15-minute products (default from
            the config). Prices before it are hourly values repeated four
            times and carry no shape, so they are excluded.
    """
    tz = cfg.market.timezone
    start = regime_start or cfg.market.quarter_hour_mtu_start
    idx = pd.DatetimeIndex(qh.index)
    days, slots, quarter = local_slots(idx, tz)
    in_regime = np.asarray([d >= start for d in days], dtype=bool)
    price = qh[PRICE].where(in_regime)
    dev = deviation_from_hour(price)

    X = calendar_features(idx, tz)
    X["quarter"] = quarter
    sources: dict[str, FeatureSource] = {c: FeatureSource(None, None) for c in X.columns}

    def add(col: str, values: np.ndarray | pd.Series, series: str, latest: pd.Series) -> None:
        X[col] = np.asarray(values, dtype="float64")
        sources[col] = FeatureSource(series, pd.Series(latest.to_numpy(), index=idx))

    dmat = _slot_matrix(dev, days, slots)
    for k in (1, 2, 7):
        src = _shift_days(days, k)
        add(f"dev_d{k}_same_slot", _lookup(dmat, src, slots, tz), PRICE, _day_end_ts(src, tz))
    d1 = _shift_days(days, 1)
    d1_end = _day_end_ts(d1, tz)
    mean7 = dmat.rolling(7, min_periods=5).mean()  # day x = mean over x-6..x
    add("dev_7d_mean_same_slot", _lookup(mean7, d1, slots, tz), PRICE, d1_end)

    # Ramp of the hourly price around this hour on D-1: the shape inside an
    # hour follows the direction the price moves through it.
    hours = slots // 4
    hmean = hourly_mean(price)
    hmat = _slot_matrix(hmean, days, slots).T.groupby(np.arange(SLOTS_PER_DAY) // 4).mean().T
    hramp = _within_day_gradient(hmat)
    add("price_d1_hour_ramp", _lookup(hramp, d1, hours, tz, 1), PRICE, d1_end)
    add("price_d1_hour_level", _lookup(hmat, d1, hours, tz, 1), PRICE, d1_end)

    if "load_forecast" in qh:
        lf = qh["load_forecast"]
        now = pd.Series(idx)
        add("load_forecast_dev", deviation_from_hour(lf).to_numpy(), "load_forecast", now)
        lfmat = _slot_matrix(lf, days, slots)
        lf_grad = _within_day_gradient(lfmat)
        add(
            "load_forecast_slot_ramp",
            _lookup(lf_grad, days, slots),
            "load_forecast",
            _day_end_ts(days, tz),
        )
    if "residual_load" in qh:
        rdev = _slot_matrix(deviation_from_hour(qh["residual_load"]), days, slots)
        d2 = _shift_days(days, 2)
        add(
            "residual_load_d2_dev",
            _lookup(rdev, d2, slots, tz),
            "residual_load",
            _day_end_ts(d2, tz),
        )

    origin = pd.Series([day_ahead_decision_time(d, tz) for d in days], index=idx, name="origin_utc")
    table = FeatureTable(
        task=task,
        X=X,
        y=dev.rename("actual"),
        origin=origin,
        reference=X["dev_d1_same_slot"].rename("reference"),
        sources=sources,
        notes=[f"Shape target: quarter-hour price minus its hourly mean, from {start}."],
    )
    assert_no_leakage(table, cfg)
    return _complete_rows(table.subset(in_regime))
