"""Calendar features in local (Europe/Berlin) time, known at any forecast origin."""

from __future__ import annotations

import datetime as dt

import holidays
import numpy as np
import pandas as pd

from powertrade.data.timeutils import BERLIN


def german_holidays(years: range) -> set[object]:
    """Nationwide German public holidays (dates) for ``years``."""
    return set(holidays.country_holidays("DE", years=list(years)).keys())


def calendar_features(index: pd.DatetimeIndex, tz: str = BERLIN) -> pd.DataFrame:
    """Calendar features of each target timestamp.

    Columns: ``hour``, ``dow`` (0 = Monday), ``month``, ``season`` (0 winter,
    1 spring, 2 summer, 3 autumn), ``is_weekend``, ``is_holiday`` (nationwide
    German public holiday), ``is_bridge_day`` (working day between a holiday
    and a weekend), and cyclic encodings of hour and day of year.
    """
    local = index.tz_convert(tz)
    frame = pd.DataFrame(index=index)
    frame["hour"] = local.hour
    frame["dow"] = local.day_of_week
    frame["month"] = local.month
    frame["season"] = (local.month % 12) // 3
    frame["is_weekend"] = (local.day_of_week >= 5).astype(int)
    days = pd.Index(local.date)
    years = range(int(local.year.min()), int(local.year.max()) + 1) if len(index) else range(0)
    hol = german_holidays(years)
    is_hol = np.array([d in hol for d in days], dtype=bool)
    frame["is_holiday"] = is_hol.astype(int)
    dow = local.day_of_week.to_numpy()
    prev_hol = np.array([(d - dt.timedelta(days=1)) in hol for d in days], dtype=bool)
    next_hol = np.array([(d + dt.timedelta(days=1)) in hol for d in days], dtype=bool)
    bridge = ((dow == 4) & prev_hol) | ((dow == 0) & next_hol)
    frame["is_bridge_day"] = (bridge & ~is_hol).astype(int)
    frame["hour_sin"] = np.sin(2 * np.pi * local.hour / 24)
    frame["hour_cos"] = np.cos(2 * np.pi * local.hour / 24)
    doy = local.day_of_year
    frame["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    frame["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    return frame
