"""Page 1: market overview (actual data and Phase 4 fundamentals)."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from powertrade.visualization import charts, ui

MAX_POINTS = 6_000  # above this the price line is shown as daily means


def _window(frame: pd.DataFrame, tz: str, start: dt.date, end: dt.date) -> pd.DataFrame:
    local = pd.DatetimeIndex(frame.index).tz_convert(tz)
    out = frame.copy()
    out.index = local
    mask = (local.date >= start) & (local.date <= end)
    return out[mask]


def render() -> None:
    ctx = ui.context()
    ui.header(
        "Market overview",
        "German-Luxembourg day-ahead price and its fundamental drivers. All times Europe/Berlin.",
        ("actual",),
    )
    resolution = st.radio(
        "Resolution",
        ["hour", "quarterhour"],
        horizontal=True,
        help="Hourly values before 2025-10-01 are hourly auction prices; after, the mean "
        "of the four 15-minute prices. The 15-minute file repeats hourly prices "
        "before 2025-10-01.",
    )
    data = ui.market(resolution)
    if data is None or "price_da" not in data:
        ui.missing("processed market data", "data")
        ui.footer()
        return

    price = data["price_da"].dropna()
    local_days = pd.DatetimeIndex(price.index).tz_convert(ctx.tz).date
    first, last = local_days.min(), local_days.max()
    default_start = max(first, last - dt.timedelta(days=90))
    picked = st.date_input("Delivery days", (default_start, last), min_value=first, max_value=last)
    if not isinstance(picked, tuple) or len(picked) != 2:
        st.caption("Pick a start and an end day.")
        ui.footer()
        return
    start, end = picked
    window = _window(data, ctx.tz, start, end)
    p = window["price_da"].dropna()
    if p.empty:
        st.warning("No prices in the chosen window.")
        ui.footer()
        return

    step_h = 1.0 if resolution == "hour" else 0.25
    cols = st.columns(4)
    cols[0].metric("Mean price", f"{p.mean():,.1f} EUR/MWh")
    cols[1].metric("Min / max", f"{p.min():,.1f} / {p.max():,.1f}")
    cols[2].metric("Hours with negative price", f"{(p < 0).sum() * step_h:,.0f}")
    cols[3].metric("Intervals", f"{len(p):,}")

    if len(p) > MAX_POINTS:
        daily = p.groupby(pd.DatetimeIndex(p.index).date).agg(["mean", "min", "max"])
        daily.index = pd.to_datetime(daily.index)
        daily.columns = ["daily mean", "daily min", "daily max"]
        fig = charts.lines(
            daily,
            "Day-ahead price, daily mean and range",
            "EUR/MWh",
            "EUR/MWh",
            dashed=("daily min", "daily max"),
        )
    else:
        fig = charts.lines(p.to_frame("day-ahead price"), "Day-ahead price", "EUR/MWh", "EUR/MWh")
    ui.chart(fig)

    if "residual_load" in window:
        rl = window["residual_load"] / 1000.0  # stored as mean MW
        ui.chart(
            charts.scatter(
                rl,
                window["price_da"],
                "Price against residual load",
                "residual load (GW)",
                "EUR/MWh",
            )
        )
        st.caption(
            "Residual load = load minus wind and solar generation (actual, average GW "
            "over the interval)."
        )

    st.subheader("Full history (from `powertrade-trading` fundamentals)")
    stats = ui.trading_file("fundamentals", "price_statistics.csv")
    if stats is None:
        ui.missing("fundamentals", "trading")
    else:
        ui.table(stats.set_index("year").round(3))
        left, right = st.columns(2)
        with left:
            profile = ui.trading_file("fundamentals", "hourly_profile.csv")
            if profile is not None:
                profile = profile.set_index(profile.columns[0])
                profile.index.name = "hour"
                ui.chart(charts.heatmap(profile, "Mean price by local hour and year", "EUR/MWh"))
        with right:
            slope = ui.trading_file("fundamentals", "merit_order_slope.csv")
            if slope is not None:
                s = slope.set_index("year")["slope_eur_per_gw"]
                ui.chart(
                    charts.bars(
                        s,
                        "Merit-order slope: price change per GW residual load",
                        "EUR/MWh per GW",
                        "EUR/MWh per GW",
                    )
                )
        corr = ui.trading_file("fundamentals", "driver_correlations.csv")
        if corr is not None:
            ui.chart(
                charts.heatmap(
                    corr.set_index("year").T,
                    "Correlation of price with each driver, by year",
                    "Pearson r",
                    diverging=True,
                    height=320,
                )
            )
        shape = ui.trading_file("fundamentals", "quarter_hour_shape.csv")
        if shape is not None:
            q = shape.set_index("quarter_in_hour")["mean"]
            q.index = [f"quarter {int(i) + 1}" for i in q.index]
            ui.chart(
                charts.bars(
                    q,
                    "15-minute auction: mean deviation of each quarter from "
                    "its hourly mean (from 2025-10-01)",
                    "EUR/MWh",
                    "EUR/MWh",
                )
            )
    ui.footer()
