"""Unified engine: point-in-time views, look-ahead corruption, consistency with Phase 4.

All data here are synthetic test inputs, not market data.
"""

from __future__ import annotations

import copy
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from powertrade.backtest.engine import run_backtest
from powertrade.backtest.market import MarketData
from powertrade.backtest.run import (
    BacktestConfig,
    CapitalChargeConfig,
    build_jobs,
    build_market,
    capital_coverage_grid,
    common_day_comparison,
)
from powertrade.backtest.strategies import BatteryDispatch, DoNothing, ShapeTrade, SpreadTrade
from powertrade.config import PlatformConfig, load_config
from powertrade.data.availability import day_ahead_decision_time
from powertrade.optimization.battery import BatteryParams
from powertrade.optimization.dispatch import run_dispatch
from powertrade.trading import strategy_a
from powertrade.trading.costs import CostModel
from powertrade.trading.experiment import load_trading_config
from powertrade.trading.strategy_a import ShapeTradeParams
from powertrade.trading.strategy_b import SpreadTradeParams

TZ = "Europe/Berlin"
COSTS = CostModel(exchange_fee_eur_mwh=0.1, bid_ask_haircut_eur_mwh=0.25, slippage_eur_mwh=1.0)
BAT = BatteryParams(10, 20, 0.938, 0.938, 0.05, 0.95, 0.5, 2.0, 5.0)
QH_START = dt.date(2025, 10, 1)


def synthetic_frames(start: str = "2025-05-01", days: int = 170, seed: int = 0):  # type: ignore[no-untyped-def]
    s = pd.Timestamp(start).tz_localize(TZ)
    qidx = pd.date_range(s, s + pd.DateOffset(days=days), freq="15min", inclusive="left")
    qidx = qidx.tz_convert("UTC").rename("timestamp_utc")
    rng = np.random.default_rng(seed)
    hour = qidx.tz_convert(TZ).hour.to_numpy()
    base = 80 + 30 * np.sin(2 * np.pi * (hour - 6) / 24)
    hourly_noise = np.repeat(rng.normal(0, 12, len(qidx) // 4), 4)
    regime_qh = np.asarray(qidx.tz_convert(TZ).date) >= QH_START
    price = base + hourly_noise + np.where(regime_qh, rng.normal(0, 6, len(qidx)), 0.0)
    qh = pd.DataFrame(
        {
            "price_da": price,
            "id_aep": price + rng.normal(1.5, 9, len(qidx)),
            "load_forecast": 50_000 + rng.normal(0, 800, len(qidx)),
        },
        index=qidx,
    )
    hourly = qh.groupby(qidx.floor("h")).mean()
    hourly.index.name = "timestamp_utc"
    origin = [
        day_ahead_decision_time(d, TZ) for d in pd.DatetimeIndex(hourly.index).tz_convert(TZ).date
    ]
    preds = pd.DataFrame(
        {
            "actual": hourly["price_da"],
            "origin_utc": origin,
            "xgboost": hourly["price_da"] + rng.normal(0, 10, len(hourly)),
        },
        index=hourly.index,
    )
    return hourly, qh, preds


def corrupt_after(market: MarketData, instant: pd.Timestamp, seed: int = 99) -> MarketData:
    """Copy of ``market`` where every value published after ``instant`` is garbage."""
    out = copy.deepcopy(market)
    rng = np.random.default_rng(seed)
    cut = instant.as_unit("ns").value
    for entry in out._series.values():
        late = entry.published_ns > cut
        vals = entry.values.to_numpy(copy=True)
        vals[late] = rng.normal(0, 1e4, late.sum())
        entry.values = pd.Series(vals, index=entry.values.index, name=entry.values.name)
    return out


@pytest.fixture(scope="module")
def data(cfg_module: PlatformConfig):  # type: ignore[no-untyped-def]
    hourly, qh, preds = synthetic_frames()
    return hourly, qh, preds, build_market(cfg_module, hourly, qh, preds)


@pytest.fixture(scope="module")
def cfg_module() -> PlatformConfig:
    from powertrade.config import load_config  # noqa: PLC0415

    return load_config()


def test_view_serves_only_published_values(data) -> None:  # type: ignore[no-untyped-def]
    *_, market = data
    day = dt.date(2025, 7, 10)
    view = market.as_of(day_ahead_decision_time(day, TZ))
    prices = view.get("price_da_h")
    last_local_day = pd.DatetimeIndex(prices.index).max().tz_convert(TZ).date()
    assert last_local_day == day - dt.timedelta(days=1)  # D-1 published at D-2 13:00
    spreads = view.get("id_aep_q")
    assert pd.DatetimeIndex(spreads.index).max().tz_convert(TZ).date() == day - dt.timedelta(days=2)
    fc = view.get("fc:xgboost")
    assert pd.DatetimeIndex(fc.index).max().tz_convert(TZ).date() == day


def _strategies() -> list:  # type: ignore[type-arg]
    a = ShapeTradeParams(k=4, threshold_eur_mwh=5.0, position_mw=10.0)
    b = SpreadTradeParams(threshold_eur_mwh=2.0, position_mw=10.0)
    return [
        ShapeTrade("A", "fc:xgboost", a, COSTS),
        SpreadTrade("B_mean", "seasonal_mean", b, COSTS, QH_START),
        SpreadTrade("B_ridge", "ridge", b, COSTS, QH_START, min_train_days=40),
        BatteryDispatch("bess_daily", "forecast_daily", BAT, "fc:xgboost"),
        BatteryDispatch("bess_roll", "rolling_horizon", BAT, "fc:xgboost"),
        BatteryDispatch("bess_qh", "rolling_horizon", BAT, "naive_d1", "price_da_q", 15),
    ]


@pytest.mark.parametrize("index", range(6))
def test_decisions_ignore_everything_published_after_gate_closure(data, index: int) -> None:  # type: ignore[no-untyped-def]
    *_, market = data
    strategy = _strategies()[index]
    day = dt.date(2025, 10, 7) if index == 5 else dt.date(2025, 8, 3)
    instant = day_ahead_decision_time(day, TZ)
    clean = strategy.decide(day, market.as_of(instant))
    strategy.reset()
    dirty = strategy.decide(day, corrupt_after(market, instant).as_of(instant))
    pd.testing.assert_frame_equal(clean.positions, dirty.positions)
    assert len(clean.positions) > 0


def test_engine_matches_phase4_strategy_a_and_battery(data) -> None:  # type: ignore[no-untyped-def]
    hourly, _, preds, market = data
    days = [dt.date(2025, 6, 1) + dt.timedelta(days=i) for i in range(30)]
    params = ShapeTradeParams(k=4, threshold_eur_mwh=5.0, position_mw=10.0)
    res = run_backtest(ShapeTrade("A", "fc:xgboost", params, COSTS), market, days)
    ref, _ = strategy_a.shape_trade(preds["xgboost"], hourly["price_da"], params, COSTS, TZ)
    ref = ref.loc[days]
    assert np.allclose(res.daily["pnl_eur"].to_numpy(), ref["pnl_eur"].to_numpy())

    eng = run_backtest(BatteryDispatch("b", "forecast_daily", BAT, "fc:xgboost"), market, days)
    old = run_dispatch("forecast_daily", hourly["price_da"], preds["xgboost"], BAT, days, TZ)
    assert np.allclose(eng.daily["pnl_eur"].to_numpy(), old.daily["pnl_eur"].to_numpy())


def test_perfect_foresight_and_do_nothing(data) -> None:  # type: ignore[no-untyped-def]
    *_, market = data
    days = [dt.date(2025, 6, 1) + dt.timedelta(days=i) for i in range(10)]
    pf = run_backtest(BatteryDispatch("pf", "perfect_foresight", BAT, "price_da_h"), market, days)
    fc = run_backtest(BatteryDispatch("fc", "forecast_daily", BAT, "fc:xgboost"), market, days)
    assert pf.perfect_foresight and not fc.perfect_foresight
    assert (pf.daily["pnl_eur"] >= fc.daily["pnl_eur"] - 1e-6).all()
    nothing = run_backtest(DoNothing(), market, days)
    assert (nothing.daily["pnl_eur"] == 0).all()


def test_missing_realised_prices_skip_the_day(data) -> None:  # type: ignore[no-untyped-def]
    hourly, qh, preds, _ = data
    hourly = hourly.copy()
    gap_day = dt.date(2025, 6, 5)
    local = pd.DatetimeIndex(hourly.index).tz_convert(TZ)
    hourly.loc[(local.date == gap_day) & (local.hour == 3), "price_da"] = np.nan
    from powertrade.config import load_config  # noqa: PLC0415

    market = build_market(load_config(), hourly, qh, preds)
    days = [dt.date(2025, 6, 4), gap_day, dt.date(2025, 6, 6)]
    res = run_backtest(BatteryDispatch("b", "forecast_daily", BAT, "fc:xgboost"), market, days)
    assert list(res.skipped) == [gap_day]
    assert len(res.daily) == 2


def test_common_day_comparison_uses_shared_days_only() -> None:
    days = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"])
    rows = [
        ("pf", "perfect_foresight", [10.0, 10.0, 10.0]),
        ("model", "tradeable", [np.nan, 5.0, 6.0]),  # starts a day later
        ("naive", "tradeable", [4.0, 4.0, 4.0]),
    ]
    frames = [
        pd.DataFrame({"day": days, "pnl_eur": v, "strategy": s, "label": lab}) for s, lab, v in rows
    ]
    daily = pd.concat(frames).dropna().assign(study="quarter_hour", family="battery")
    out = common_day_comparison(daily).set_index("strategy")
    assert (out["common_days"] == 2).all()
    assert out.loc["naive", "total_pnl_eur"] == 8.0
    assert out.loc["model", "share_of_perfect_foresight"] == 11.0 / 20.0


def test_rolling_bound_and_matching_shares(data) -> None:  # type: ignore[no-untyped-def]
    *_, market = data
    days = [dt.date(2025, 6, 1) + dt.timedelta(days=i) for i in range(10)]
    bound = run_backtest(
        BatteryDispatch("pf_roll", "perfect_foresight_rolling", BAT, "price_da_h"), market, days
    )
    roll = run_backtest(BatteryDispatch("roll", "rolling_horizon", BAT, "fc:xgboost"), market, days)
    assert bound.perfect_foresight
    assert bound.daily["pnl_eur"].sum() >= roll.daily["pnl_eur"].sum()

    d = pd.to_datetime(["2026-01-01", "2026-01-02"])
    rows = [
        ("BESS_perfect_foresight_actual", "perfect_foresight", [10.0, 10.0]),
        ("BESS_perfect_foresight_rolling_actual", "perfect_foresight", [12.0, 12.0]),
        ("BESS_rolling_horizon_x", "tradeable", [9.0, 9.0]),
        ("BESS_forecast_daily_x", "tradeable", [8.0, 8.0]),
    ]
    daily = pd.concat(
        pd.DataFrame({"day": d, "pnl_eur": v, "strategy": s, "label": lab}) for s, lab, v in rows
    ).assign(study="main", family="battery")
    out = common_day_comparison(daily).set_index("strategy")
    assert out.loc["BESS_rolling_horizon_x", "share_of_perfect_foresight"] == 18.0 / 24.0
    assert out.loc["BESS_forecast_daily_x", "share_of_perfect_foresight"] == 16.0 / 20.0
    late = common_day_comparison(daily, dt.date(2026, 1, 2), "_test")
    assert set(late["common_days"]) == {1} and set(late["study"]) == {"main_test"}


def test_spread_sensitivity_drops_flagged_quarter_hours(data) -> None:  # type: ignore[no-untyped-def]
    hourly, qh, preds, _ = data
    qh = qh.copy()
    day = dt.date(2025, 8, 3)
    local = pd.DatetimeIndex(qh.index).tz_convert(TZ)
    spike = (local.date == day) & (local.hour == 18)
    qh.loc[spike, "id_aep"] = -4000.0
    from powertrade.config import load_config  # noqa: PLC0415

    market = build_market(load_config(), hourly, qh, preds)
    b = SpreadTradeParams(threshold_eur_mwh=-1e9, position_mw=10.0)  # always trade
    raw = SpreadTrade("raw", "seasonal_mean", b, COSTS, QH_START)
    clean = SpreadTrade("clean", "seasonal_mean", b, COSTS, QH_START, exclude_outside=(-500, 5000))
    r = run_backtest(raw, market, [day]).daily
    c = run_backtest(clean, market, [day]).daily
    assert c["volume_mwh"].iloc[0] == r["volume_mwh"].iloc[0] - 4 * 2.5
    assert abs(c["pnl_eur"].iloc[0] - r["pnl_eur"].iloc[0]) > 1000


def test_cost_sensitivity_jobs_and_asset_measures() -> None:
    _, qh, _ = synthetic_frames()
    tcfg = load_trading_config()
    bcfg = BacktestConfig.model_validate(
        {
            "periods": {
                "main_start": "2025-06-01",
                "main_end": "2025-06-10",
                "quarter_hour_start": "2025-10-01",
            },
            "battery_capex_eur_per_kwh": 500.0,
            "capital_charge": {"wacc": 0.07, "lifetime_years": 15},
            "sensitivity": {
                "battery_degradation_eur_per_mwh": [10.0],
                "battery_cost_per_leg_eur_mwh": [1.0],
                "strategy_b_slippage_eur_mwh": [3.0],
            },
        }
    )
    jobs = build_jobs(load_config(), tcfg, bcfg, qh, ["xgboost"])
    cost = [j for j in jobs if j.label == "cost_sensitivity"]
    assert {j.family for j in cost} == {"battery_cost", "B_cost"}
    battery_cost = {j.strategy.name: j.strategy for j in cost if j.family == "battery_cost"}
    deg = battery_cost["BESS_forecast_daily_xgboost_degradation_10"]
    assert deg.params.degradation_eur_per_mwh == 10.0  # type: ignore[attr-defined]
    fee = battery_cost["BESS_forecast_daily_xgboost_cost_per_leg_1"]
    assert fee.params.trading_fee_eur_per_mwh == 1.0  # type: ignore[attr-defined]
    b_slip = [j for j in cost if j.family == "B_cost"]
    assert all(j.strategy.costs.slippage_eur_mwh == 3.0 for j in b_slip)  # type: ignore[attr-defined]
    # Every battery run pays the strategies' day-ahead cost and carries the asset measures.
    for job in jobs:
        if job.family == "battery":
            assert job.strategy.params.trading_fee_eur_per_mwh == tcfg.costs.per_leg  # type: ignore[attr-defined]
            assert job.capacity_mw == tcfg.battery.power_mw
            capex = 500.0 * tcfg.battery.energy_mwh * 1000
            assert job.annual_capital_charge_eur == pytest.approx(capex * 0.07 / (1 - 1.07**-15))


def test_capital_coverage_grid() -> None:
    metrics = pd.DataFrame(
        {
            "study": ["main", "main", "main"],
            "family": ["battery", "battery", "A"],
            "strategy": ["BESS_pf", "BESS_x", "A_x"],
            "label": ["perfect_foresight", "tradeable", "tradeable"],
            "annualised_pnl_eur": [2e6, 1e6, 5e5],
        }
    )
    cc = CapitalChargeConfig(wacc_grid=[0.0], lifetime_grid=[10.0])
    grid = capital_coverage_grid(metrics, 1e7, cc)
    assert list(grid["strategy"]) == ["BESS_x"]
    assert grid.loc[0, "0% / 10y"] == pytest.approx(1.0)
    assert capital_coverage_grid(metrics, None, cc).empty
