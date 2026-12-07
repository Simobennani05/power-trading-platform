"""Day-by-day battery dispatch backtest: decide, verify, settle, carry state.

Modes
-----
``perfect_foresight``
    Optimises each day on realised prices. A non-tradable upper bound.
``forecast_daily``
    Optimises day D on the price forecast available at D-1 12:00, with the
    state of charge returned to its target at the end of the day; settled at
    realised prices.
``rolling_horizon``
    Optimises a 48-hour window (day D plus day D+1) from the real state of
    charge, commits day D only and carries the end state forward. No forecast
    for D+1 exists at D-1 12:00, so D+1 uses the day-D forecast profile, an
    explicit assumption. Energy left at the window end is valued at the mean
    day-D forecast times the discharge efficiency.
``greedy``
    Charge-cheapest / discharge-dearest heuristic on the forecast.

Every committed schedule passes the independent checker before settlement.
Days without a complete forecast or realised price are skipped and reported,
never filled.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import cast

import numpy as np
import pandas as pd

from powertrade.data.timeutils import BERLIN
from powertrade.optimization.battery import (
    BatteryParams,
    greedy_schedule,
    settle,
    solve_dispatch,
)
from powertrade.optimization.checker import assert_feasible

logger = logging.getLogger(__name__)

MODES = ("perfect_foresight", "forecast_daily", "rolling_horizon", "greedy")


@dataclass
class DispatchResult:
    mode: str
    daily: pd.DataFrame
    schedule: pd.DataFrame
    skipped_days: list[dt.date] = field(default_factory=list)


def _by_day(series: pd.Series, tz: str) -> dict[dt.date, pd.Series]:
    idx = pd.DatetimeIndex(series.index)
    days = idx.tz_convert(tz).date
    return {cast(dt.date, day): grp for day, grp in series.groupby(days)}


def _next_day_proxy(day_forecast: pd.Series, next_index: pd.DatetimeIndex, tz: str) -> pd.Series:
    """Day-D forecast mapped onto day D+1 by local time of day (assumption)."""
    src_local = pd.DatetimeIndex(day_forecast.index).tz_convert(tz)
    key = src_local.hour * 60 + src_local.minute
    profile = pd.Series(day_forecast.to_numpy(), index=key).groupby(level=0).mean()
    dst_local = next_index.tz_convert(tz)
    dst_key = dst_local.hour * 60 + dst_local.minute
    values = profile.reindex(dst_key).to_numpy()
    if np.isnan(values).any():  # DST: a 25-hour day has an hour the 23/24-hour day lacks
        values = pd.Series(values).ffill().bfill().to_numpy()
    return pd.Series(values, index=next_index)


def run_dispatch(
    mode: str,
    actual: pd.Series,
    forecast: pd.Series | None,
    params: BatteryParams,
    days: list[dt.date],
    tz: str = BERLIN,
) -> DispatchResult:
    """Backtest one dispatch mode over local delivery days ``days``."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    if mode != "perfect_foresight" and forecast is None:
        raise ValueError(f"{mode} needs a forecast")
    actual_days = _by_day(actual.dropna(), tz)
    fc_days = _by_day(forecast.dropna(), tz) if forecast is not None else {}
    target = params.energy_mwh * params.soc_target
    energy = target
    rows, schedules, skipped = [], [], []

    for day in days:
        real = actual_days.get(day)
        fc = fc_days.get(day)
        if real is None or len(real) != _expected(real, day, tz):
            skipped.append(day)
            continue
        if mode != "perfect_foresight" and (fc is None or len(fc) != len(real)):
            skipped.append(day)
            continue
        start = energy
        if mode == "perfect_foresight":
            sched = solve_dispatch(real, params, start, terminal_energy_mwh=target, tz=tz)
        elif mode == "forecast_daily":
            assert fc is not None
            sched = solve_dispatch(fc, params, start, terminal_energy_mwh=target, tz=tz)
        elif mode == "greedy":
            assert fc is not None
            sched = greedy_schedule(fc, params, start)
        else:
            assert fc is not None
            nxt_index = _next_index(pd.DatetimeIndex(fc.index), tz)
            window = pd.concat([fc, _next_day_proxy(fc, nxt_index, tz)])
            terminal_value = float(fc.mean()) * params.eta_discharge
            full_sched = solve_dispatch(
                window, params, start, terminal_value_eur_per_mwh=terminal_value, tz=tz
            )
            sched = full_sched.iloc[: len(fc)].copy()
        energy = assert_feasible(sched, params, start, tz)
        outcome = settle(sched, real, params)
        rows.append({"day": day, "energy_start_mwh": start, "energy_end_mwh": energy, **outcome})
        sched = sched.assign(actual_price=real.reindex(sched.index).to_numpy())
        schedules.append(sched)

    daily = pd.DataFrame(rows).set_index("day") if rows else pd.DataFrame()
    schedule = pd.concat(schedules) if schedules else pd.DataFrame()
    if skipped:
        logger.info("%s: %d day(s) skipped for missing data", mode, len(skipped))
    return DispatchResult(mode, daily, schedule, skipped)


def _expected(series: pd.Series, day: dt.date, tz: str) -> int:
    idx = pd.DatetimeIndex(series.index)
    step_min = int((idx[1] - idx[0]).total_seconds() // 60) if len(idx) > 1 else 60
    start = pd.Timestamp(day).tz_localize(tz)
    end = pd.Timestamp(day + dt.timedelta(days=1)).tz_localize(tz)
    return int((end - start).total_seconds() // 60 // step_min)


def _next_index(index: pd.DatetimeIndex, tz: str) -> pd.DatetimeIndex:
    step = index[1] - index[0]
    day = index[0].tz_convert(tz).date() + dt.timedelta(days=1)
    start = pd.Timestamp(day).tz_localize(tz).tz_convert("UTC")
    end = pd.Timestamp(day + dt.timedelta(days=1)).tz_localize(tz).tz_convert("UTC")
    return pd.date_range(start, end, freq=step, inclusive="left")
