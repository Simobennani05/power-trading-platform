"""Point-in-time market data: what could a trader see at a given instant?

``MarketData`` holds every series together with the instant each value became
public. ``MarketData.as_of(t)`` returns a ``PointInTimeView`` that only serves
values published at or before ``t``. Strategies make decisions through such a
view, so a strategy cannot read a value that was not yet public, whatever its
code does. Realised prices for settlement come from ``MarketData.realised``,
which the engine calls only after the decision is fixed.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from powertrade.config import PlatformConfig
from powertrade.data.availability import publication_times
from powertrade.data.timeutils import BERLIN


@dataclass
class _Entry:
    values: pd.Series  # sorted by publication instant, then timestamp
    published_ns: np.ndarray  # int64 UTC nanoseconds, non-decreasing


@dataclass
class MarketData:
    """Series with publication instants. Add series with ``add``."""

    tz: str = BERLIN
    _series: dict[str, _Entry] = field(default_factory=dict)

    def add(self, name: str, values: pd.Series, published: pd.DatetimeIndex) -> None:
        """Register ``values`` (UTC index) published at ``published`` (UTC, same length)."""
        if len(values) != len(published):
            raise ValueError("values and publication instants differ in length")
        idx = pd.DatetimeIndex(values.index)
        if idx.tz is None or published.tz is None:
            raise ValueError("timestamps must be timezone-aware")
        pub = published.tz_convert("UTC").as_unit("ns").asi8
        ts = idx.tz_convert("UTC").as_unit("ns").asi8
        order = np.lexsort((ts, pub))
        series = pd.Series(values.to_numpy()[order], index=idx[order], name=name)
        keep = series.notna().to_numpy()
        self._series[name] = _Entry(series[keep], pub[order][keep])

    def add_with_rule(
        self, name: str, values: pd.Series, rule_name: str, cfg: PlatformConfig
    ) -> None:
        """Register a series whose publication follows a configured availability rule."""
        rule = cfg.availability_rules[rule_name]
        pub = publication_times(pd.DatetimeIndex(values.index), rule, self.tz)
        self.add(name, values, pub)

    def names(self) -> list[str]:
        return sorted(self._series)

    def as_of(self, instant: pd.Timestamp) -> PointInTimeView:
        """View of everything published at or before ``instant``."""
        if instant.tzinfo is None:
            raise ValueError("instant must be timezone-aware")
        return PointInTimeView(self, pd.Timestamp(instant).tz_convert("UTC"))

    def realised(self, name: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        """All values in ``[start, end)``, published or not. For settlement only."""
        entry = self._series[name]
        s = entry.values
        idx = pd.DatetimeIndex(s.index)
        return s[(idx >= start) & (idx < end)].sort_index()


@dataclass(frozen=True)
class PointInTimeView:
    """Read-only view of ``MarketData`` as known at ``instant``."""

    market: MarketData
    instant: pd.Timestamp

    def get(
        self, name: str, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None
    ) -> pd.Series:
        """Values of ``name`` published by ``instant``, restricted to ``[start, end)``."""
        if name not in self.market._series:
            return pd.Series(dtype="float64", index=pd.DatetimeIndex([], tz="UTC"), name=name)
        entry = self.market._series[name]
        cut = int(np.searchsorted(entry.published_ns, self.instant.as_unit("ns").value, "right"))
        known = entry.values.iloc[:cut]
        idx = pd.DatetimeIndex(known.index)
        mask = np.ones(len(known), dtype=bool)
        if start is not None:
            mask &= idx >= start
        if end is not None:
            mask &= idx < end
        return known[mask].sort_index()

    @property
    def tz(self) -> str:
        return self.market.tz


def day_bounds(day: dt.date, tz: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """UTC start and end of a local delivery day."""
    start = pd.Timestamp(day).tz_localize(tz).tz_convert("UTC")
    end = pd.Timestamp(day + dt.timedelta(days=1)).tz_localize(tz).tz_convert("UTC")
    return start, end


def expected_intervals(day: dt.date, minutes: int, tz: str) -> int:
    start, end = day_bounds(day, tz)
    return int((end - start).total_seconds() // 60 // minutes)
