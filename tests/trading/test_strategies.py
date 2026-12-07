"""Strategy A and B rules on controlled inputs (not market data)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from powertrade.analysis import fundamentals
from powertrade.config import PlatformConfig
from powertrade.trading import strategy_a, strategy_b
from powertrade.trading.costs import CostModel
from powertrade.trading.experiment import (
    load_trading_config,
    previous_day_forecast,
    run_battery,
    run_fundamentals,
    run_strategy_a,
    run_strategy_b,
)

TZ = "Europe/Berlin"
COSTS = CostModel(exchange_fee_eur_mwh=0.1, bid_ask_haircut_eur_mwh=0.4, slippage_eur_mwh=1.0)


def local_range(start: str, days: int, freq: str) -> pd.DatetimeIndex:
    s = pd.Timestamp(start).tz_localize(TZ)
    return pd.date_range(s, s + pd.DateOffset(days=days), freq=freq, inclusive="left").tz_convert(
        "UTC"
    )


def test_shape_trade_pnl_and_energy_neutrality() -> None:
    idx = local_range("2024-02-01", 1, "h")
    actual = pd.Series(np.arange(24, dtype=float) * 10, index=idx)
    params = strategy_a.ShapeTradeParams(k=2, threshold_eur_mwh=0.0, position_mw=5.0)
    daily, pos = strategy_a.shape_trade(actual, actual, params, COSTS, TZ)
    row = daily.iloc[0]
    assert row["traded"]
    # Buy hours 0, 1 (0, 10), sell hours 22, 23 (220, 230), 5 MW each.
    gross = 5 * (220 + 230 - 0 - 10)
    assert row["pnl_eur"] == pytest.approx(gross - 4 * 5 * COSTS.per_leg)
    assert pos["position_mw"].sum() == 0


def test_shape_trade_skips_when_forecast_spread_is_below_costs() -> None:
    idx = local_range("2024-02-01", 1, "h")
    flat = pd.Series(50.0, index=idx)
    params = strategy_a.ShapeTradeParams(k=3, threshold_eur_mwh=1.0, position_mw=1.0)
    daily, _ = strategy_a.shape_trade(flat, flat * 3, params, COSTS, TZ)
    assert not daily["traded"].any()
    assert daily["pnl_eur"].sum() == 0


def test_spread_features_use_only_spreads_published_before_gate_closure() -> None:
    idx = local_range("2024-01-01", 60, "15min")
    rng = np.random.default_rng(0)
    spread = pd.Series(rng.normal(0, 10, len(idx)), index=idx)
    target_day = dt.date(2024, 2, 15)
    base = strategy_b.spread_features(spread, idx, TZ)
    corrupted = spread.copy()
    days = idx.tz_convert(TZ).date
    # Spreads of D-1 onward are not public at D-1 12:00 (ID-AEP of D-1 appears at D 12:00).
    corrupted[days >= target_day - dt.timedelta(days=1)] = 1e6
    after = strategy_b.spread_features(corrupted, idx, TZ)
    on_day = days == target_day
    pd.testing.assert_frame_equal(base[on_day], after[on_day])
    # D-2 is public at D-1 12:00 and must be used.
    assert np.allclose(
        base.loc[on_day, "spread_d2"].to_numpy(),
        spread[days == target_day - dt.timedelta(days=2)].to_numpy(),
    )


def test_ridge_trains_only_on_targets_published_before_each_month() -> None:
    idx = local_range("2023-09-01", 180, "15min")
    rng = np.random.default_rng(1)
    spread = pd.Series(rng.normal(0, 10, len(idx)), index=idx)
    feats = strategy_b.spread_features(spread, idx, TZ)
    days = idx.tz_convert(TZ).date
    test_days = [dt.date(2024, 2, 1) + dt.timedelta(days=i) for i in range(29)]
    base = strategy_b.expected_spread_ridge(feats, spread, test_days, min_train_days=60, tz=TZ)
    late = spread.copy()
    late[days >= dt.date(2024, 1, 31)] = -1e5  # targets not yet published on Jan 31 12:00
    after = strategy_b.expected_spread_ridge(feats, late, test_days, min_train_days=60, tz=TZ)
    feb = (days >= dt.date(2024, 2, 1)) & (days < dt.date(2024, 3, 1))
    assert base[feb].notna().all()
    pd.testing.assert_series_equal(base[feb], after[feb])


def test_products_are_hourly_before_mtu_change_and_quarter_hours_after() -> None:
    idx = local_range("2025-09-30", 2, "15min")
    keys = strategy_b.product_keys(idx, dt.date(2025, 10, 1), TZ)
    first_day = idx.tz_convert(TZ).date == dt.date(2025, 9, 30)
    assert len(set(keys[first_day])) == 24
    assert len(set(keys[~first_day])) == 96


def test_spread_trade_holds_one_direction_per_hourly_product() -> None:
    idx = local_range("2024-03-05", 1, "15min")
    da = pd.Series(50.0, index=idx)
    id_ = pd.Series(60.0, index=idx)  # spread +10 everywhere
    expected = pd.Series(np.tile([20.0, 20.0, -5.0, 1.0], 24), index=idx)  # hour mean +9
    params = strategy_b.SpreadTradeParams(threshold_eur_mwh=0.0, position_mw=4.0)
    trades = strategy_b.spread_trade(expected, da, id_, params, COSTS, dt.date(2025, 10, 1), TZ)
    assert (trades["direction"] == 1).all()
    round_trip = COSTS.per_leg + COSTS.intraday_leg
    assert trades["pnl_eur"].sum() == pytest.approx(96 * 1.0 * (10 - round_trip))


def test_previous_day_forecast_uses_local_wall_clock() -> None:
    idx = local_range("2024-03-30", 2, "h")  # 24-hour day then the 23-hour DST day
    price = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    naive = previous_day_forecast(price, TZ)
    second = idx.tz_convert(TZ).date == dt.date(2024, 3, 31)
    local_hours = idx[second].tz_convert(TZ).hour
    assert np.allclose(naive[second].to_numpy(), local_hours.to_numpy())


def test_fundamentals_tables() -> None:
    idx = local_range("2023-01-01", 400, "h")
    rng = np.random.default_rng(2)
    rl = rng.normal(40_000, 8_000, len(idx))
    hourly = pd.DataFrame(
        {"price_da": 2e-3 * rl + rng.normal(0, 5, len(idx)) - 10, "residual_load": rl, "load": rl},
        index=idx,
    )
    stats = fundamentals.price_statistics(hourly["price_da"], TZ)
    assert list(stats.index) == [2023, 2024]
    slope = fundamentals.merit_order_slope(hourly, tz=TZ)
    assert slope.loc[2023, "slope_eur_per_gw"] == pytest.approx(2.0, rel=0.05)
    corr = fundamentals.driver_correlations(hourly, tz=TZ)
    assert corr.loc["all", "residual_load"] > 0.9


def test_experiment_runs_end_to_end_on_synthetic_inputs(
    tmp_path: Path, cfg: PlatformConfig
) -> None:
    """Smoke test of every part of the study on a short synthetic history."""
    tcfg = load_trading_config()
    tcfg = tcfg.model_copy(
        update={
            "periods": tcfg.periods.model_copy(
                update={
                    "test_start": dt.date(2025, 7, 1),
                    "test_end": dt.date(2025, 10, 1),
                    "quarter_hour_start": dt.date(2025, 10, 1),
                    "quarter_hour_end": dt.date(2025, 10, 6),
                }
            ),
            "strategy_b": tcfg.strategy_b.model_copy(update={"min_train_days": 30}),
        }
    )
    qidx = local_range("2025-03-01", 220, "15min")
    rng = np.random.default_rng(3)
    hour = qidx.tz_convert(TZ).hour.to_numpy()
    da_q = pd.Series(80 + 30 * np.sin(2 * np.pi * (hour - 6) / 24), index=qidx)
    da_q = da_q + np.repeat(rng.normal(0, 10, len(qidx) // 4), 4)
    qh = pd.DataFrame(
        {
            "price_da": da_q,
            "id_aep": da_q + rng.normal(1, 8, len(qidx)),
            "load_forecast": 50_000 + rng.normal(0, 500, len(qidx)),
        }
    )
    hourly = qh.groupby(qidx.floor("h")).mean()
    hourly["residual_load"] = 30_000 + rng.normal(0, 3_000, len(hourly))
    preds = pd.DataFrame({"actual": hourly["price_da"]})
    for m in tcfg.forecasts.models:
        preds[m] = hourly["price_da"] + rng.normal(0, 12, len(hourly))
    a = run_strategy_a(hourly, preds, tcfg, TZ, tmp_path / "a")
    assert set(a["signal"]) == {*tcfg.forecasts.models, "perfect_foresight"}
    pf = a.set_index("signal").loc["perfect_foresight", "total_pnl_eur"]
    assert pf >= a["total_pnl_eur"].max() - 1e-6
    b = run_strategy_b(qh, cfg, tcfg, TZ, tmp_path / "b")
    assert b is not None and {"seasonal_mean", "ridge", "perfect_foresight"} <= set(b["signal"])
    bat = run_battery(hourly, qh, preds, tcfg, TZ, tmp_path / "bat")
    assert set(bat["study"]) == {"hourly_mtu_test", "quarter_hour_mtu"}
    run_fundamentals(hourly, qh, tcfg, TZ, tmp_path / "f")
    assert (tmp_path / "f" / "price_statistics.csv").exists()


def test_previous_day_forecast_handles_autumn_dst_and_merit_slope_handles_gaps() -> None:
    """Regressions found in the real-data run: 25-hour day shift and NaN rows."""
    idx = local_range("2025-10-25", 3, "15min")
    price = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    naive = previous_day_forecast(price, TZ)
    assert naive.notna().sum() > 0
    hourly = pd.DataFrame(
        {"price_da": np.arange(48.0), "residual_load": np.arange(48.0) * 1000},
        index=local_range("2024-01-01", 2, "h"),
    )
    hourly.iloc[3:6, 1] = np.nan
    slope = fundamentals.merit_order_slope(hourly, tz=TZ)
    assert slope.loc[2024, "n"] == 45
