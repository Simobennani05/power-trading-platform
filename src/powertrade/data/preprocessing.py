"""Cleaning: units, duplicates, grid alignment, resampling and market regimes.

Rules that protect correctness:

* Values are **never invented**. Missing intervals stay NaN; aggregation to a
  coarser resolution requires every sub-interval to be present.
* Duplicated timestamps keep the last value served, and conflicting
  duplicates are counted and reported.
* Timestamps that do not sit on the expected MTU grid are rejected.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from powertrade.data.errors import SourceResponseError
from powertrade.data.timeutils import BERLIN, MTU_MINUTES, utc_grid

logger = logging.getLogger(__name__)

HOURLY_MTU = "hourly_mtu"
QUARTER_HOUR_MTU = "quarter_hour_mtu"


@dataclass(frozen=True)
class CleaningLog:
    """What cleaning did to one series."""

    n_raw: int
    n_duplicates: int
    n_conflicting_duplicates: int
    n_off_grid: int
    n_outside_window: int


def to_mean_mw(values: pd.Series, unit: str, resolution_minutes: int) -> pd.Series:
    """Convert a volume series to mean power in MW.

    Args:
        values: raw values.
        unit: ``"MWh_per_interval"`` (SMARD), ``"MW"`` or ``"GW"``.
        resolution_minutes: interval length of ``values``.
    """
    if unit == "MWh_per_interval":
        return values / (resolution_minutes / 60.0)
    if unit == "MW":
        return values.copy()
    if unit == "GW":
        return values * 1000.0
    raise ValueError(f"unknown volume unit {unit!r}")


def native_minutes(index: pd.DatetimeIndex) -> int | None:
    """Most common spacing of an index in minutes (``None`` if < 2 points)."""
    if len(index) < 2:
        return None
    diffs = np.diff(index.as_unit("ns").asi8) // 60_000_000_000
    values, counts = np.unique(diffs[diffs > 0], return_counts=True)
    return int(values[np.argmax(counts)]) if len(values) else None


def clean_series(
    raw: pd.Series, start: pd.Timestamp, end: pd.Timestamp, minutes: int
) -> tuple[pd.Series, CleaningLog]:
    """Deduplicate, check grid alignment and reindex onto the full UTC grid.

    Args:
        raw: UTC-indexed values at an MTU of ``minutes``.
        start, end: UTC window ``[start, end)``.
        minutes: expected interval length.

    Returns:
        The cleaned series on the complete grid (NaN where absent) and a log.

    Raises:
        SourceResponseError: if any timestamp is off the expected grid.
    """
    n_raw = len(raw)
    in_window = raw[(raw.index >= start) & (raw.index < end)]
    n_outside = n_raw - len(in_window)
    dup_mask = in_window.index.duplicated(keep=False)
    n_dup = int(in_window.index.duplicated(keep="last").sum())
    n_conflict = 0
    if dup_mask.any():
        groups = in_window[dup_mask].groupby(level=0)
        n_conflict = int((groups.nunique(dropna=False) > 1).sum())
        if n_conflict:
            logger.warning(
                "%d timestamps have conflicting duplicate values; keeping last", n_conflict
            )
    dedup = in_window[~in_window.index.duplicated(keep="last")].sort_index()
    dedup_index = pd.DatetimeIndex(dedup.index)
    step_ns = minutes * 60 * 1_000_000_000
    off_grid = (dedup_index.as_unit("ns").asi8 - start.value) % step_ns != 0
    if off_grid.any():
        raise SourceResponseError(
            f"{int(off_grid.sum())} timestamps are not on the {minutes}-minute grid, e.g. "
            f"{dedup_index[off_grid][:3].tolist()}"
        )
    resolution = {v: k for k, v in MTU_MINUTES.items()}[minutes]
    grid = utc_grid(start, end, resolution)
    cleaned = dedup.reindex(grid)
    cleaned.index.name = "timestamp_utc"
    log = CleaningLog(
        n_raw=n_raw,
        n_duplicates=n_dup,
        n_conflicting_duplicates=n_conflict,
        n_off_grid=0,
        n_outside_window=n_outside,
    )
    return cleaned, log


def aggregate_to_hourly(quarter_hourly: pd.Series) -> pd.Series:
    """Mean of the four quarter-hours of each UTC hour; NaN unless all 4 exist.

    For mean MW this is the hourly mean power. For prices after the
    15-minute MTU go-live it is an **average of four distinct prices**, not a
    tradeable hourly price: callers must keep the market-regime label.
    """
    grouped = quarter_hourly.groupby(pd.DatetimeIndex(quarter_hourly.index).floor("h"))
    hourly: pd.Series = grouped.mean().where(grouped.count() == 4)
    hourly.index.name = "timestamp_utc"
    return hourly


def expand_hourly_to_quarter_hours(hourly: pd.Series) -> pd.Series:
    """Repeat each hourly value over its four quarter-hours.

    Only valid for **prices of hourly products** (before the 15-minute MTU
    go-live), where the quarter-hour price genuinely equals the hourly
    price; this is how SMARD itself serves those periods.
    """
    parts = [hourly.set_axis(hourly.index + pd.Timedelta(minutes=15 * k)) for k in range(4)]
    out: pd.Series = pd.concat(parts).sort_index()
    out.index.name = "timestamp_utc"
    return out


def split_resolutions(
    quarter_grid: pd.Series,
    *,
    is_price: bool,
    regime: pd.Series,
    allow_hourly_values: bool,
) -> tuple[pd.Series, pd.Series]:
    """Derive honest quarter-hour and hourly series from a 15-minute grid.

    Some sources mix native resolutions (hourly values stamped at :00, and
    15-minute values). Per UTC hour:

    * four quarter-hours present -> hourly value is their mean;
    * only the :00 value present -> it is an **hourly** value: kept in the
      hourly series; in the quarter-hour series it is repeated over the hour
      only for prices of hourly products (``regime == hourly_mtu``), and
      otherwise left missing, because a 15-minute value cannot be recovered;
    * anything else -> hourly value is missing.

    Args:
        quarter_grid: values on a complete 15-minute UTC grid (NaN = missing).
        is_price: whether the values are prices.
        regime: day-ahead MTU regime for each timestamp of ``quarter_grid``.
        allow_hourly_values: whether the source may serve hourly values at
            :00 (Energy-Charts). For a pure 15-minute source (SMARD
            ``quarterhour``) a lone :00 value is a gap, not an hourly value.

    Returns:
        ``(quarter_hourly, hourly)`` series.
    """
    qidx = pd.DatetimeIndex(quarter_grid.index)
    hours = qidx.floor("h")
    count = quarter_grid.notna().groupby(hours).sum()
    is_top = qidx.minute == 0
    top_present = quarter_grid[is_top].notna()
    top_present.index = hours[is_top]
    hour_only = (count == 1) & top_present.reindex(count.index, fill_value=False)
    if not allow_hourly_values:
        hour_only[:] = False

    hourly = quarter_grid.groupby(hours).mean().where(count == 4)
    top_values = quarter_grid[is_top]
    top_values.index = hours[is_top]
    hourly = hourly.where(~hour_only, top_values.reindex(hourly.index))
    hourly.index.name = "timestamp_utc"

    quarter = quarter_grid.copy()
    hour_only_q = pd.Series(hour_only.reindex(hours).to_numpy(), index=quarter.index)
    if hour_only_q.any():
        if is_price:
            repeat = hour_only_q & (regime == HOURLY_MTU)
            quarter[repeat] = hourly.reindex(hours).to_numpy()[repeat.to_numpy()]
            quarter[hour_only_q & ~repeat] = np.nan
        else:
            quarter[hour_only_q] = np.nan
    return quarter, hourly


def market_regime(
    index: pd.DatetimeIndex, quarter_hour_start: dt.date, tz: str = BERLIN
) -> pd.Series:
    """Day-ahead MTU regime of each timestamp, by local delivery day."""
    days = pd.Series(index.tz_convert(tz).date, index=index)
    labels = np.where(days >= quarter_hour_start, QUARTER_HOUR_MTU, HOURLY_MTU)
    return pd.Series(labels, index=index, name="da_mtu_regime")
