"""Risk metrics against hand-computed values."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from powertrade.risk.metrics import (
    expected_shortfall,
    exposure_profile,
    max_drawdown,
    risk_metrics,
    value_at_risk,
)


def test_drawdown_counts_from_zero_and_finds_trough() -> None:
    pnl = pd.Series([-5.0, 10.0, -3.0, -4.0, 6.0], index=list("abcde"))
    mdd, peak, trough = max_drawdown(pnl)
    # Equity: -5, 5, 2, -2, 4 -> peak 5 at b, trough -2 at d.
    assert mdd == 7.0 and peak == "b" and trough == "d"
    first_loss, _, _ = max_drawdown(pd.Series([-5.0, 1.0]))
    assert first_loss == 5.0


def test_var_and_expected_shortfall() -> None:
    pnl = pd.Series(np.arange(-50, 50, dtype=float))  # 100 equally likely outcomes
    assert value_at_risk(pnl, 0.95) == pytest.approx(46.0)
    assert expected_shortfall(pnl, 0.95) == pytest.approx(np.mean([50, 49, 48, 47, 46]))


def test_ratios_are_annualised_and_undefined_without_risk() -> None:
    pnl = pd.Series([1.0, 3.0] * 50)
    m = risk_metrics(pnl)
    assert m["sharpe"] == pytest.approx(2.0 / pnl.std(ddof=1) * math.sqrt(365))
    assert math.isnan(m["sortino"])  # no losing day
    assert math.isnan(m["profit_factor"])
    flat = risk_metrics(pd.Series([2.0] * 10))
    assert math.isnan(flat["sharpe"])
    assert flat["max_drawdown_eur"] == 0.0 and math.isnan(flat["calmar"])


def test_win_rate_profit_factor_and_capital_return() -> None:
    pnl = pd.Series([10.0, -5.0, 20.0, -5.0])
    m = risk_metrics(pnl, capital_eur=1000.0)
    assert m["win_rate"] == 0.5
    assert m["profit_factor"] == pytest.approx(30 / 10)
    assert m["annual_return_pct"] == pytest.approx(100 * 5.0 * 365 / 1000)


def test_exposure_profile_by_season_and_hour() -> None:
    idx = pd.date_range("2024-07-01", periods=48, freq="h", tz="UTC")
    exp = pd.Series(np.where(np.arange(48) % 2 == 0, 10.0, -10.0), index=idx)
    prof = exposure_profile(exp, "Europe/Berlin")
    assert set(prof.index.get_level_values("season")) == {"summer"}
    assert (prof["mean_abs_mw"] == 10.0).all()


def test_pnl_without_worst_five_days() -> None:
    pnl = pd.Series([10.0, -50.0, 3.0, -1.0, 7.0, -20.0, 2.0, -4.0])
    m = risk_metrics(pnl)
    assert m["pnl_ex_worst5_eur"] == 10.0 + 7.0 + 3.0
