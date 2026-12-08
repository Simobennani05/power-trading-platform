"""Risk metrics against hand-computed values."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from powertrade.risk.metrics import (
    annuity_factor,
    expected_shortfall,
    exposure_profile,
    max_drawdown,
    monthly_sharpe,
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


def test_annuity_factor() -> None:
    # 7 % over 15 years: about 10.98 % of the investment a year.
    assert annuity_factor(0.07, 15) == pytest.approx(0.07 / (1 - 1.07**-15))
    assert annuity_factor(0.07, 15) == pytest.approx(0.1098, abs=1e-4)
    assert annuity_factor(0.0, 10) == pytest.approx(0.1)


def test_monthly_sharpe_uses_month_totals() -> None:
    days = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    # Constant within a month, alternating 1 and 2 per day between months.
    pnl = pd.Series([1.0 if d.month % 2 else 2.0 for d in days], index=days.date)
    totals = pnl.groupby([days.year, days.month]).sum()
    expected = totals.mean() / totals.std(ddof=1) * math.sqrt(12)
    assert monthly_sharpe(pnl) == pytest.approx(expected)
    assert math.isnan(monthly_sharpe(pnl.iloc[:200]))  # under 12 months


def test_asset_measures_per_mw_and_capital_charge() -> None:
    pnl = pd.Series([100.0, 300.0] * 10)
    m = risk_metrics(pnl, 1e6, capacity_mw=2.0, annual_capital_charge_eur=146_000.0)
    assert m["eur_per_mw_year"] == pytest.approx(200 * 365 / 2)
    assert m["capital_charge_coverage"] == pytest.approx(200 * 365 / 146_000)
