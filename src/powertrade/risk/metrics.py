"""Risk and performance metrics on a daily P&L series in EUR.

Conventions:

* ``sharpe_monthly`` uses calendar-month totals x sqrt(12): daily P&L is
  seasonal and autocorrelated, so the daily ratio overstates risk-adjusted return.
* Sharpe and Sortino are annualised ratios of daily P&L: mean / std x sqrt(365)
  (calendar days, since power is delivered every day). They are undefined (NaN)
  when the denominator is zero, never infinite.
* VaR and Expected Shortfall are historical, on daily P&L, reported as positive
  losses in EUR.
* ``pnl_ex_worst5_eur`` is the total P&L without the five worst days.
* Maximum drawdown is in EUR on cumulative P&L. Calmar = annualised P&L / max
  drawdown.
* Percentage returns are reported only when a capital base (EUR) is given,
  e.g. the battery's capex.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365.0


def _ratio(num: float, den: float) -> float:
    return float(num / den) if den > 0 and math.isfinite(den) else float("nan")


def max_drawdown(pnl: pd.Series) -> tuple[float, object, object]:
    """Largest peak-to-trough fall of cumulative P&L (EUR), with peak and trough labels."""
    if pnl.empty:
        return float("nan"), None, None
    equity = pnl.cumsum()
    # Start from zero so a loss on day one counts as a drawdown.
    peak = equity.cummax().clip(lower=0.0)
    dd = peak - equity
    trough = dd.idxmax()
    if dd.max() <= 0:
        return 0.0, None, None
    peak_label = equity.loc[:trough].idxmax() if equity.loc[:trough].max() > 0 else None
    return float(dd.max()), peak_label, trough


def value_at_risk(pnl: pd.Series, level: float) -> float:
    """Historical VaR: loss exceeded on (1 - level) of days (positive EUR)."""
    if pnl.empty:
        return float("nan")
    return float(-np.quantile(pnl.to_numpy(), 1 - level, method="lower"))


def expected_shortfall(pnl: pd.Series, level: float) -> float:
    """Mean loss on the days at or beyond the VaR (positive EUR)."""
    if pnl.empty:
        return float("nan")
    cutoff = np.quantile(pnl.to_numpy(), 1 - level, method="lower")
    tail = pnl[pnl <= cutoff]
    return float(-tail.mean())


def annuity_factor(rate: float, years: float) -> float:
    """Share of an investment to recover each year at ``rate`` over ``years`` (annuity)."""
    if years <= 0:
        raise ValueError("years must be positive")
    if rate == 0:
        return 1.0 / years
    return float(rate / (1.0 - (1.0 + rate) ** -years))


def monthly_sharpe(pnl: pd.Series) -> float:
    """Sharpe ratio of calendar-month P&L totals x sqrt(12); NaN below 12 months.

    Daily P&L of a battery or a shape trade is seasonal and autocorrelated, so
    scaling a daily ratio by sqrt(365) overstates it. Monthly totals absorb most
    of that dependence.
    """
    if pnl.empty:
        return float("nan")
    idx = pd.to_datetime(pd.Index(pnl.index))
    monthly = pnl.groupby([idx.year, idx.month]).sum()
    if len(monthly) < 12:
        return float("nan")
    return _ratio(float(monthly.mean()), float(monthly.std(ddof=1))) * math.sqrt(12)


def risk_metrics(
    pnl: pd.Series,
    capital_eur: float | None = None,
    *,
    capacity_mw: float | None = None,
    annual_capital_charge_eur: float | None = None,
) -> dict[str, float]:
    """All headline metrics for one daily P&L series.

    For an asset (the battery), ``capital_eur`` gives the return on capital,
    ``capacity_mw`` the P&L per MW and year, and ``annual_capital_charge_eur``
    (capex x annuity factor) the share of the yearly capital cost the P&L covers.
    """
    pnl = pnl.astype("float64").dropna()
    n = len(pnl)
    mean = float(pnl.mean()) if n else float("nan")
    std = float(pnl.std(ddof=1)) if n > 1 else float("nan")
    downside = pnl.clip(upper=0.0)
    downside_dev = float(np.sqrt((downside**2).mean())) if n else float("nan")
    mdd, _, _ = max_drawdown(pnl)
    annual = mean * DAYS_PER_YEAR
    gains = float(pnl[pnl > 0].sum())
    losses = float(-pnl[pnl < 0].sum())
    out = {
        "days": float(n),
        "total_pnl_eur": float(pnl.sum()),
        # Total without the five worst days: shows how much a result rests on its tail.
        "pnl_ex_worst5_eur": float(pnl.sum() - pnl.nsmallest(5).sum()) if n > 5 else float("nan"),
        "mean_daily_pnl_eur": mean,
        "std_daily_pnl_eur": std,
        "annualised_pnl_eur": annual,
        "sharpe": _ratio(mean, std) * math.sqrt(DAYS_PER_YEAR),
        "sortino": _ratio(mean, downside_dev) * math.sqrt(DAYS_PER_YEAR),
        "sharpe_monthly": monthly_sharpe(pnl),
        "var_95_eur": value_at_risk(pnl, 0.95),
        "es_95_eur": expected_shortfall(pnl, 0.95),
        "var_99_eur": value_at_risk(pnl, 0.99),
        "es_99_eur": expected_shortfall(pnl, 0.99),
        "max_drawdown_eur": mdd,
        "calmar": _ratio(annual, mdd),
        "win_rate": float((pnl > 0).mean()) if n else float("nan"),
        "profit_factor": _ratio(gains, losses),
        "worst_day_eur": float(pnl.min()) if n else float("nan"),
        "best_day_eur": float(pnl.max()) if n else float("nan"),
    }
    if capital_eur:
        out["annual_return_pct"] = 100 * annual / capital_eur
    if capacity_mw:
        out["eur_per_mw_year"] = annual / capacity_mw
    if annual_capital_charge_eur:
        out["capital_charge_coverage"] = annual / annual_capital_charge_eur
    return out


def worst_days(pnl: pd.Series, n: int = 10) -> pd.DataFrame:
    return pnl.nsmallest(n).rename("pnl_eur").to_frame()


SEASONS = {
    12: "winter",
    1: "winter",
    2: "winter",
    3: "spring",
    4: "spring",
    5: "spring",
    6: "summer",
    7: "summer",
    8: "summer",
    9: "autumn",
    10: "autumn",
    11: "autumn",
}


def exposure_profile(exposure_mw: pd.Series, tz: str) -> pd.DataFrame:
    """Mean absolute and mean signed position (MW) by local hour and season."""
    if exposure_mw.empty:
        return pd.DataFrame()
    local = pd.DatetimeIndex(exposure_mw.index).tz_convert(tz)
    season = pd.Index([SEASONS[m] for m in local.month], name="season")
    hour = pd.Index(local.hour, name="hour")
    g = exposure_mw.groupby([season, hour])
    return pd.DataFrame({"mean_abs_mw": g.apply(lambda s: s.abs().mean()), "mean_mw": g.mean()})


def by_period(pnl: pd.Series, labels: pd.Series, capital_eur: float | None = None) -> pd.DataFrame:
    """Metrics per period label (for example year or market regime)."""
    rows = {}
    for label, grp in pnl.groupby(labels):
        rows[label] = risk_metrics(grp, capital_eur)
    out = pd.DataFrame(rows).T
    out.index.name = "period"
    return out
