"""Time conventions: UTC storage, Europe/Berlin delivery days.

Conventions used throughout the platform:

* A timestamp identifies the **start** of a market time unit (MTU) and is a
  timezone-aware UTC instant. UTC is unique across DST changes.
* A **delivery day** is a local Europe/Berlin calendar day, from local
  midnight to the next local midnight. It lasts 23 h (last Sunday of March),
  25 h (last Sunday of October) or 24 h.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

import numpy as np
import pandas as pd

BERLIN = "Europe/Berlin"

MTU_MINUTES: dict[str, int] = {"quarterhour": 15, "hour": 60}


def to_utc_timestamp(value: str | dt.datetime | pd.Timestamp) -> pd.Timestamp:
    """Convert to a tz-aware UTC timestamp; naive input is rejected."""
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        raise ValueError(f"naive timestamp {value!r}: pass an explicit timezone")
    return ts.tz_convert("UTC")


def delivery_day_bounds_utc(
    start_day: dt.date, end_day: dt.date, tz: str = BERLIN
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """UTC bounds of the local delivery days ``[start_day, end_day)``."""
    if end_day <= start_day:
        raise ValueError("end_day must be after start_day")
    start = pd.Timestamp(start_day).tz_localize(tz).tz_convert("UTC")
    end = pd.Timestamp(end_day).tz_localize(tz).tz_convert("UTC")
    return start, end


def utc_grid(start: pd.Timestamp, end: pd.Timestamp, resolution: str) -> pd.DatetimeIndex:
    """Complete UTC grid of MTU starts in ``[start, end)``."""
    minutes = MTU_MINUTES[resolution]
    grid = pd.date_range(start, end, freq=f"{minutes}min", inclusive="left", tz="UTC")
    grid.name = "timestamp_utc"
    return grid


def delivery_day(index: pd.DatetimeIndex, tz: str = BERLIN) -> pd.Index:
    """Local delivery day (``datetime.date``) of each UTC timestamp."""
    return pd.Index(index.tz_convert(tz).date, name="delivery_day")


def expected_intervals_per_day(day: dt.date, resolution: str, tz: str = BERLIN) -> int:
    """Number of MTUs in a local delivery day (handles 23 h / 25 h days)."""
    start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1), tz)
    hours = (end - start) / pd.Timedelta(hours=1)
    return round(hours * 60 / MTU_MINUTES[resolution])


def local_calendar(index: pd.DatetimeIndex, tz: str = BERLIN) -> pd.DataFrame:
    """Local calendar columns for a UTC index.

    Columns: ``timestamp_local``, ``delivery_day``, ``utc_offset_h`` (1 or 2),
    ``is_dst`` and ``mtu_of_day`` (0-based position of the MTU inside its
    delivery day, so the repeated 02:00 hour on 25 h days stays distinct).
    """
    local = index.tz_convert(tz)
    frame = pd.DataFrame(index=index)
    frame["timestamp_local"] = local
    frame["delivery_day"] = local.date
    offsets = [ts.utcoffset() for ts in local]
    frame["utc_offset_h"] = [
        o.total_seconds() / 3600 if o is not None else float("nan") for o in offsets
    ]
    frame["is_dst"] = frame["utc_offset_h"] == 2
    frame["mtu_of_day"] = frame.groupby("delivery_day").cumcount()
    return frame


def spring_gap_hours(days: Iterable[dt.date], tz: str = BERLIN) -> dict[dt.date, int]:
    """Local hour skipped by the clock change on each short (23-hour) day in ``days``.

    In Europe/Berlin the clocks jump from 02:00 to 03:00 on the last Sunday of
    March, so that day has no local hour 2.
    """
    out: dict[dt.date, int] = {}
    for day in set(days):
        start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1), tz)
        if (end - start) >= pd.Timedelta(hours=24):
            continue
        hours = set(pd.date_range(start, end, freq="h", inclusive="left").tz_convert(tz).hour)
        missing = sorted(set(range(24)) - hours)
        if missing:
            out[day] = int(missing[0])
    return out


def last_complete_day(series: pd.Series, minutes: int, tz: str = BERLIN) -> dt.date:
    """Last local delivery day on which every ``minutes``-long interval has a value.

    Used by every study to decide where the data ends, so that a day that is
    only partly published is never treated as complete.
    """
    s = series.dropna()
    if s.empty:
        raise ValueError("no data")
    days = pd.Index(pd.DatetimeIndex(s.index).tz_convert(tz).date)
    counts = pd.Series(1, index=days).groupby(level=0).size()
    for day in sorted(counts.index, reverse=True):
        start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1), tz)
        if counts[day] == int((end - start).total_seconds() // (60 * minutes)):
            return day  # type: ignore[no-any-return]
    raise ValueError("no complete day")


def previous_day_same_time(
    values: pd.Series, target: pd.DatetimeIndex, tz: str = BERLIN
) -> pd.Series:
    """Value at the same local wall-clock time on the previous day, for each target.

    On the repeated autumn hour the first occurrence is used. A wall-clock time
    that did not exist on the previous day (the spring gap, 02:00 to 03:00) takes
    the value one hour later on that same day.
    """
    wall = pd.DatetimeIndex(values.index).tz_convert(tz).tz_localize(None)
    by_wall = pd.Series(values.to_numpy(), index=wall)
    by_wall = by_wall[~by_wall.index.duplicated()]
    wall_prev = target.tz_convert(tz).tz_localize(None) - pd.Timedelta(days=1)
    out = by_wall.reindex(wall_prev).to_numpy(dtype="float64", copy=True)
    localized = wall_prev.tz_localize(
        tz, ambiguous=np.ones(len(wall_prev), dtype=bool), nonexistent="NaT"
    )
    gap = np.asarray(localized.isna())
    if gap.any():
        out[gap] = by_wall.reindex(wall_prev[gap] + pd.Timedelta(hours=1)).to_numpy()
    return pd.Series(out, index=target)
