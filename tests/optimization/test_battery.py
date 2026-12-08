"""Battery MILP, checker and dispatch modes on hand-made price profiles.

All prices here are controlled test inputs, not market data.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from powertrade.optimization.battery import (
    BatteryParams,
    greedy_schedule,
    settle,
    solve_dispatch,
)
from powertrade.optimization.checker import (
    ScheduleViolationError,
    assert_feasible,
    check_schedule,
)
from powertrade.optimization.dispatch import run_dispatch

TZ = "Europe/Berlin"


def day_index(day: str, freq: str = "h") -> pd.DatetimeIndex:
    start = pd.Timestamp(day).tz_localize(TZ)
    end = start + pd.DateOffset(days=1)
    return pd.date_range(start, end, freq=freq, inclusive="left").tz_convert("UTC")


def ideal(**kw: float) -> BatteryParams:
    base = {
        "power_mw": 1.0,
        "energy_mwh": 2.0,
        "eta_charge": 1.0,
        "eta_discharge": 1.0,
        "soc_min": 0.0,
        "soc_max": 1.0,
        "soc_target": 0.0,
    }
    base.update(kw)
    return BatteryParams(**base)  # type: ignore[arg-type]


def test_two_level_prices_give_textbook_arbitrage() -> None:
    idx = day_index("2024-03-05")
    prices = pd.Series(np.where(np.arange(24) < 12, 10.0, 100.0), index=idx)
    params = ideal()
    sched = solve_dispatch(prices, params, 0.0, terminal_energy_mwh=0.0, tz=TZ)
    out = settle(sched, prices, params)
    # Fill 2 MWh at 10, sell 2 MWh at 100.
    assert out["pnl_eur"] == pytest.approx(2 * (100 - 10))
    assert check_schedule(sched, params, 0.0, tz=TZ) == []


def test_efficiency_and_degradation_reduce_profit() -> None:
    idx = day_index("2024-03-05")
    prices = pd.Series(np.where(np.arange(24) < 12, 10.0, 100.0), index=idx)
    params = ideal(eta_charge=0.9, eta_discharge=0.9, degradation_eur_per_mwh=5.0)
    sched = solve_dispatch(prices, params, 0.0, terminal_energy_mwh=0.0, tz=TZ)
    out = settle(sched, prices, params)
    # Discharging 2 MWh of stored energy delivers 1.8 MWh; storing 2 MWh takes 2/0.9.
    expected = 1.8 * (100 - 5) - (2 / 0.9) * 10
    assert out["pnl_eur"] == pytest.approx(expected, rel=1e-6)


def test_trading_fee_is_charged_on_both_legs() -> None:
    idx = day_index("2024-03-05")
    prices = pd.Series(np.where(np.arange(24) < 12, 10.0, 100.0), index=idx)
    params = ideal(trading_fee_eur_per_mwh=0.5)
    sched = solve_dispatch(prices, params, 0.0, terminal_energy_mwh=0.0, tz=TZ)
    out = settle(sched, prices, params)
    # 2 MWh bought and 2 MWh sold, each paying 0.5 EUR/MWh.
    assert out["fees_eur"] == pytest.approx(2.0)
    assert out["pnl_eur"] == pytest.approx(2 * (100 - 10) - 2.0)
    # A spread below the two-leg fee is not worth trading.
    flat = pd.Series(np.where(np.arange(24) < 12, 10.0, 10.5), index=idx)
    sched = solve_dispatch(flat, params, 0.0, terminal_energy_mwh=0.0, tz=TZ)
    assert settle(sched, flat, params)["pnl_eur"] == pytest.approx(0.0, abs=1e-6)


def test_negative_prices_do_not_cause_simultaneous_charge_and_discharge() -> None:
    idx = day_index("2024-06-02")
    prices = pd.Series(-50.0, index=idx)
    params = ideal(eta_charge=0.9, eta_discharge=0.9, soc_target=0.5)
    sched = solve_dispatch(prices, params, 1.0, terminal_energy_mwh=1.0, tz=TZ)
    both = (sched["charge_mw"] > 1e-9) & (sched["discharge_mw"] > 1e-9)
    assert not both.any()
    assert check_schedule(sched, params, 1.0, tz=TZ) == []


def test_cycle_cap_is_respected() -> None:
    idx = day_index("2024-03-05")
    prices = pd.Series(np.tile([0.0, 100.0], 12), index=idx)
    params = ideal(max_cycles_per_day=1.0)
    sched = solve_dispatch(prices, params, 0.0, terminal_energy_mwh=0.0, tz=TZ)
    assert sched["discharge_mw"].sum() <= params.energy_mwh + 1e-6


def test_checker_rejects_impossible_schedule() -> None:
    idx = day_index("2024-03-05")[:3]
    bad = pd.DataFrame({"charge_mw": [1.5, 0.5, 0.0], "discharge_mw": [0.0, 0.5, 0.0]}, index=idx)
    problems = check_schedule(bad, ideal(), 0.0, tz=TZ)
    assert "power above rating" in problems
    assert "simultaneous charge and discharge" in problems
    with pytest.raises(ScheduleViolationError):
        assert_feasible(bad, ideal(), 0.0, tz=TZ)
    empty_too_far = pd.DataFrame({"charge_mw": [0.0] * 3, "discharge_mw": [1.0] * 3}, index=idx)
    assert "state of charge outside limits" in check_schedule(empty_too_far, ideal(), 0.0)


def test_greedy_schedule_is_feasible() -> None:
    idx = day_index("2024-03-05")
    rng = np.random.default_rng(1)
    prices = pd.Series(rng.normal(80, 30, 24), index=idx)
    params = ideal(soc_min=0.1, soc_max=0.9, soc_target=0.5, eta_charge=0.95, eta_discharge=0.95)
    sched = greedy_schedule(prices, params, 1.0)
    assert check_schedule(sched, params, 1.0, tz=TZ) == []


@pytest.mark.parametrize("day", ["2024-03-31", "2024-10-27"])  # 23- and 25-hour days
def test_dst_days_quarter_hour_dispatch(day: str) -> None:
    idx = day_index(day, "15min")
    assert len(idx) in (92, 100)
    prices = pd.Series(np.sin(np.arange(len(idx)) / 10) * 50 + 60, index=idx)
    params = ideal(soc_target=0.5)
    sched = solve_dispatch(prices, params, 1.0, terminal_energy_mwh=1.0, tz=TZ)
    assert check_schedule(sched, params, 1.0, tz=TZ) == []


def _days_series(start: str, n_days: int, seed: int) -> pd.Series:
    idx = pd.date_range(
        pd.Timestamp(start).tz_localize(TZ),
        pd.Timestamp(start).tz_localize(TZ) + pd.DateOffset(days=n_days),
        freq="h",
        inclusive="left",
    ).tz_convert("UTC")
    hour = idx.tz_convert(TZ).hour.to_numpy()
    rng = np.random.default_rng(seed)
    return pd.Series(
        70 + 30 * np.sin(2 * np.pi * (hour - 6) / 24) + rng.normal(0, 8, len(idx)), index=idx
    )


def test_perfect_foresight_bounds_forecast_modes_and_missing_days_are_skipped() -> None:
    actual = _days_series("2024-05-01", 6, seed=0)
    forecast = actual + np.random.default_rng(5).normal(0, 15, len(actual))
    days = [dt.date(2024, 5, 1) + dt.timedelta(days=i) for i in range(6)]
    forecast.iloc[30] = np.nan  # day 2 has an incomplete forecast
    params = BatteryParams(
        power_mw=1,
        energy_mwh=2,
        eta_charge=0.95,
        eta_discharge=0.95,
        soc_min=0.05,
        soc_max=0.95,
        soc_target=0.5,
        max_cycles_per_day=2,
        degradation_eur_per_mwh=2,
    )
    pf = run_dispatch("perfect_foresight", actual, None, params, days, TZ)
    fd = run_dispatch("forecast_daily", actual, forecast, params, days, TZ)
    roll = run_dispatch("rolling_horizon", actual, forecast, params, days, TZ)
    greedy = run_dispatch("greedy", actual, forecast, params, days, TZ)
    assert fd.skipped_days == [dt.date(2024, 5, 2)] == roll.skipped_days
    assert pf.skipped_days == []
    common = fd.daily.index
    # Same start and end state per day, so perfect foresight is an upper bound.
    assert (pf.daily.loc[common, "pnl_eur"] >= fd.daily["pnl_eur"] - 1e-6).all()
    for res in (fd, roll, greedy):
        assert len(res.daily) == 5
        assert np.isfinite(res.daily["pnl_eur"]).all()
    # Rolling horizon carries the real state of charge from day to day.
    ends = roll.daily["energy_end_mwh"].to_numpy()[:-1]
    starts = roll.daily["energy_start_mwh"].to_numpy()[1:]
    assert np.allclose(ends, starts)


def test_forecast_mode_never_sees_realised_prices() -> None:
    """Changing realised prices changes settlement, never the committed schedule."""
    actual = _days_series("2024-05-01", 2, seed=0)
    forecast = _days_series("2024-05-01", 2, seed=9)
    days = [dt.date(2024, 5, 1), dt.date(2024, 5, 2)]
    params = ideal(soc_target=0.5)
    a = run_dispatch("forecast_daily", actual, forecast, params, days, TZ)
    b = run_dispatch("forecast_daily", actual * -3 + 17, forecast, params, days, TZ)
    cols = ["charge_mw", "discharge_mw"]
    pd.testing.assert_frame_equal(a.schedule[cols], b.schedule[cols])
    assert not np.allclose(a.daily["pnl_eur"], b.daily["pnl_eur"])
