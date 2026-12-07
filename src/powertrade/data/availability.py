"""Publication instants: when could a market participant have seen a value?

Every series carries an availability rule (see ``availability_rules`` in the
config). Forecasting and trading code must only use values whose
publication instant is at or before the decision time; the leakage guard in
the feature layer (Phase 3) relies on these functions.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from powertrade.config.models import AvailabilityRule
from powertrade.data.timeutils import BERLIN


def publication_times(
    index: pd.DatetimeIndex, rule: AvailabilityRule, tz: str = BERLIN
) -> pd.DatetimeIndex:
    """UTC publication instant of the value at each UTC timestamp.

    ``delivery_day_offset``: a value delivered on local day D is public at
    local ``rule.time`` on day ``D + rule.offset_days``.
    """
    if rule.kind != "delivery_day_offset":  # pragma: no cover - guarded by config schema
        raise ValueError(f"unsupported availability rule {rule.kind!r}")
    days = pd.Series(index.tz_convert(tz).date, index=index)
    unique_days = pd.Index(days.unique())
    published = {
        day: pd.Timestamp(dt.datetime.combine(day + dt.timedelta(days=rule.offset_days), rule.time))
        .tz_localize(tz)
        .tz_convert("UTC")
        for day in unique_days
    }
    out = pd.DatetimeIndex(days.map(published), name="published_utc")
    return out


def available_mask(
    index: pd.DatetimeIndex,
    rule: AvailabilityRule,
    decision_time: pd.Timestamp,
    tz: str = BERLIN,
) -> pd.Series:
    """Boolean mask: which values were public at ``decision_time`` (tz-aware)."""
    if decision_time.tzinfo is None:
        raise ValueError("decision_time must be timezone-aware")
    pub = publication_times(index, rule, tz)
    return pd.Series(pub <= decision_time.tz_convert("UTC"), index=index, name="available")


def day_ahead_decision_time(
    delivery_day: dt.date, tz: str = BERLIN, gate_closure: dt.time = dt.time(12, 0)
) -> pd.Timestamp:
    """UTC instant of day-ahead gate closure for ``delivery_day`` (D-1 12:00 local)."""
    local = dt.datetime.combine(delivery_day - dt.timedelta(days=1), gate_closure)
    return pd.Timestamp(local).tz_localize(tz).tz_convert("UTC")
