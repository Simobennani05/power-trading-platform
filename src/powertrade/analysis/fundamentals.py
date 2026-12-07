"""Descriptive analysis of day-ahead prices and their fundamental drivers.

All functions describe realised data after the fact; none of them feeds a
trading decision.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from powertrade.data.timeutils import BERLIN

DRIVERS = ("load", "residual_load", "wind_onshore", "wind_offshore", "solar")


def price_statistics(price: pd.Series, tz: str = BERLIN) -> pd.DataFrame:
    """Yearly price level, dispersion, negative and extreme hours."""
    local = pd.DatetimeIndex(price.index).tz_convert(tz)
    g = price.groupby(local.year)
    days = local.date
    daily_range = price.groupby(days).agg(lambda s: s.max() - s.min())
    daily_year = pd.Index([d.year for d in daily_range.index])
    out = pd.DataFrame(
        {
            "n": g.size(),
            "mean": g.mean(),
            "median": g.median(),
            "std": g.std(),
            "min": g.min(),
            "max": g.max(),
            "share_negative": g.apply(lambda s: (s < 0).mean()),
            "hours_negative": g.apply(lambda s: int((s < 0).sum())),
            "share_above_200": g.apply(lambda s: (s > 200).mean()),
            "mean_daily_range": daily_range.groupby(daily_year).mean(),
        }
    )
    out.index.name = "year"
    return out


def driver_correlations(
    hourly: pd.DataFrame, price: str = "price_da", tz: str = BERLIN
) -> pd.DataFrame:
    """Pearson correlation of the price with each available driver, by year."""
    cols = [c for c in DRIVERS if c in hourly]
    if "wind_onshore" in hourly and "wind_offshore" in hourly:
        hourly = hourly.assign(wind_total=hourly["wind_onshore"] + hourly["wind_offshore"])
        cols.append("wind_total")
    local = pd.DatetimeIndex(hourly.index).tz_convert(tz)
    rows = {}
    for year, grp in hourly.groupby(local.year):
        rows[year] = {c: grp[price].corr(grp[c]) for c in cols}
    rows["all"] = {c: hourly[price].corr(hourly[c]) for c in cols}
    out = pd.DataFrame(rows).T
    out.index = out.index.astype(str)
    out.index.name = "year"
    return out


def merit_order_slope(
    hourly: pd.DataFrame, price: str = "price_da", driver: str = "residual_load", tz: str = BERLIN
) -> pd.DataFrame:
    """OLS slope of price on residual load (EUR/MWh per GW), by year."""
    data = hourly[[price, driver]].dropna()
    local = pd.DatetimeIndex(data.index).tz_convert(tz)
    rows = {}
    for year, grp in data.groupby(local.year):
        x = grp[driver].to_numpy() / 1000.0
        y = grp[price].to_numpy()
        if len(x) < 2 or np.std(x) == 0:
            continue
        slope, intercept = np.polyfit(x, y, 1)
        r2 = np.corrcoef(x, y)[0, 1] ** 2
        rows[year] = {"slope_eur_per_gw": slope, "intercept": intercept, "r2": r2, "n": len(x)}
    out = pd.DataFrame(rows).T
    out.index.name = "year"
    return out


def hourly_profile(price: pd.Series, tz: str = BERLIN) -> pd.DataFrame:
    """Mean price by local hour of day (rows) and year (columns)."""
    local = pd.DatetimeIndex(price.index).tz_convert(tz)
    return price.groupby([local.hour, local.year]).mean().unstack()


def quarter_hour_shape(da_qh: pd.Series, tz: str = BERLIN) -> pd.DataFrame:
    """Spread of each quarter-hour price to its hourly mean (15-minute auction only).

    Returns statistics of ``p_qh - mean_hour(p)`` by quarter-hour position.
    """
    idx = pd.DatetimeIndex(da_qh.index)
    hour_mean = da_qh.groupby(idx.floor("h")).transform("mean")
    dev = da_qh - hour_mean
    pos = idx.tz_convert(tz).minute // 15
    g = dev.groupby(pos)
    out = pd.DataFrame(
        {
            "n": g.size(),
            "mean": g.mean(),
            "std": g.std(),
            "mean_abs": g.apply(lambda s: s.abs().mean()),
        }
    )
    out.index.name = "quarter_in_hour"
    return out
