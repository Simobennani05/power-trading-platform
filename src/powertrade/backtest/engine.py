"""One engine for every strategy: decide, commit, verify, settle, carry state.

For each local delivery day D the engine

1. builds the point-in-time view at the strategy's decision instant
   (day-ahead gate closure, D-1 12:00 Europe/Berlin);
2. asks the strategy for a decision using only that view;
3. hands the decision and the realised prices of D to the strategy's
   ``settle`` (which must verify physical feasibility where relevant);
4. records P&L, volume and positions, and carries the strategy's state.

Perfect-foresight strategies are built on the same engine but receive a view
as of the end of time; their results carry ``perfect_foresight=True``.
Days a strategy cannot decide (missing inputs) or the engine cannot settle
(missing realised prices) are skipped and reported, never filled.
"""

from __future__ import annotations

import datetime as dt
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from powertrade.backtest.market import MarketData, PointInTimeView
from powertrade.data.availability import day_ahead_decision_time

logger = logging.getLogger(__name__)

END_OF_TIME = pd.Timestamp("2262-04-01", tz="UTC")


@dataclass
class Decision:
    """What a strategy commits to for one delivery day."""

    positions: pd.DataFrame  # indexed by delivery interval (UTC); columns are strategy-specific
    info: dict[str, Any] = field(default_factory=dict)


@dataclass
class Settlement:
    pnl_eur: float
    volume_mwh: float
    cost_eur: float = 0.0
    exposure_mw: pd.Series | None = None  # signed net position per interval, for risk
    info: dict[str, Any] = field(default_factory=dict)


class Skip(Exception):  # noqa: N818 - a control-flow signal, not an error
    """Raised by a strategy that cannot act on a day; the reason is reported."""


class Strategy(ABC):
    """Interface of a backtestable strategy."""

    name: str = "strategy"
    perfect_foresight: bool = False

    def reset(self) -> None:  # noqa: B027 - optional hook, no state by default
        """Clear carried state before a run."""

    @abstractmethod
    def decide(self, day: dt.date, view: PointInTimeView) -> Decision:
        """Decision for ``day`` from information in ``view`` only."""

    @abstractmethod
    def settle(self, day: dt.date, decision: Decision, market: MarketData) -> Settlement:
        """Value the decision at realised prices (``market.realised``)."""


@dataclass
class BacktestResult:
    strategy: str
    perfect_foresight: bool
    daily: pd.DataFrame
    exposure: pd.Series
    skipped: dict[dt.date, str]


def run_backtest(
    strategy: Strategy,
    market: MarketData,
    days: list[dt.date],
    gate_closure: dt.time = dt.time(12, 0),
) -> BacktestResult:
    """Run ``strategy`` over local delivery ``days`` in order."""
    strategy.reset()
    rows: list[dict[str, Any]] = []
    exposures: list[pd.Series] = []
    skipped: dict[dt.date, str] = {}
    for day in days:
        instant = (
            END_OF_TIME
            if strategy.perfect_foresight
            else day_ahead_decision_time(day, market.tz, gate_closure)
        )
        try:
            decision = strategy.decide(day, market.as_of(instant))
            outcome = strategy.settle(day, decision, market)
        except Skip as exc:
            skipped[day] = str(exc)
            continue
        rows.append(
            {
                "day": day,
                "pnl_eur": outcome.pnl_eur,
                "volume_mwh": outcome.volume_mwh,
                "cost_eur": outcome.cost_eur,
                "traded": outcome.volume_mwh > 0,
                **{k: v for k, v in outcome.info.items() if isinstance(v, int | float | bool)},
            }
        )
        if outcome.exposure_mw is not None:
            exposures.append(outcome.exposure_mw)
    if skipped:
        logger.info("%s: %d day(s) skipped", strategy.name, len(skipped))
    daily = pd.DataFrame(rows).set_index("day") if rows else pd.DataFrame()
    exposure = pd.concat(exposures).sort_index() if exposures else pd.Series(dtype="float64")
    return BacktestResult(strategy.name, strategy.perfect_foresight, daily, exposure, skipped)
