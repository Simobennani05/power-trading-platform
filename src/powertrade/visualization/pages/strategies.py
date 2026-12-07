"""Page 3: trading strategies A (day-ahead shape) and B (intraday minus day-ahead)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from powertrade.visualization import charts, loaders, ui

A_SIGNALS_NOTE = (
    "Each day, buy the k cheapest and sell the k dearest forecast hours of the next day, "
    "same volume, so the position is energy-neutral. Trade only if the forecast spread "
    "exceeds the threshold. Settled at the realised day-ahead prices."
)
B_NOTE = (
    "Buy (sell) day-ahead in products where the intraday reference price (ID-AEP) is "
    "expected above (below) the day-ahead price by more than the threshold, and close the "
    "position intraday at ID-AEP. ID-AEP is a volume-weighted average of continuous intraday "
    "trades, a proxy for an achievable intraday price, not an executable quote."
)


def _daily(folder: str, signals: list[str]) -> pd.DataFrame:
    out = {}
    for s in signals:
        frame = ui.trading_file(folder, f"daily_{s}.csv")
        if frame is not None:
            out[s] = frame.set_index(pd.to_datetime(frame["day"]))["pnl_eur"]
    return pd.DataFrame(out)


def _ordered(signals: list[str]) -> list[str]:
    """Perfect foresight last, so tradeable signals take the first colours."""
    return [s for s in signals if s != "perfect_foresight"] + (
        ["perfect_foresight"] if "perfect_foresight" in signals else []
    )


def _strategy_a() -> None:
    ctx = ui.context()
    p = ctx.trading.strategy_a
    st.markdown(A_SIGNALS_NOTE)
    st.caption(
        f"k = {p.k} hours, threshold {p.threshold_eur_mwh} EUR/MWh, {p.position_mw} MW per leg."
    )
    summary = ui.trading_file("strategy_a", "summary.csv")
    if summary is None:
        ui.missing("Strategy A results", "trading")
        return
    ui.table(summary.set_index("signal").round(2))
    signals = _ordered(list(summary["signal"]))
    daily = _daily("strategy_a", signals)
    if daily.empty:
        return
    ui.chart(
        charts.lines(
            daily.cumsum(),
            "Strategy A: cumulative P&L after costs",
            "EUR",
            "EUR",
            dashed=("perfect_foresight",),
        )
    )
    st.caption("Dashed: perfect foresight (realised prices as the signal), an upper bound.")
    tradeable = [s for s in signals if s != "perfect_foresight"]
    if tradeable:
        sig = st.selectbox("Signal for the spread check", tradeable)
        frame = ui.trading_file("strategy_a", f"daily_{sig}.csv")
        if frame is not None:
            traded = frame[frame["traded"].astype(bool)]
            ui.chart(
                charts.scatter(
                    traded["expected_spread"],
                    traded["realised_spread"],
                    f"Forecast against realised {p.k}-hour spread, {sig}",
                    "forecast spread (EUR/MWh)",
                    "realised spread (EUR/MWh)",
                )
            )


def _strategy_b() -> None:
    ctx = ui.context()
    p = ctx.trading.strategy_b
    st.markdown(B_NOTE)
    st.caption(
        f"Threshold {p.threshold_eur_mwh} EUR/MWh, {p.position_mw} MW per product. "
        "Products are hours before 2025-10-01 and quarter-hours from then on."
    )
    summary = ui.trading_file("strategy_b", "summary.csv")
    if summary is None:
        ui.missing("Strategy B results", "trading")
        return
    ui.table(summary.set_index(["signal", "regime"]).round(2))
    signals = _ordered(list(dict.fromkeys(summary["signal"])))
    daily = _daily("strategy_b", signals)
    if not daily.empty:
        ui.chart(
            charts.lines(
                daily.fillna(0.0).cumsum(),
                "Strategy B: cumulative P&L after costs",
                "EUR",
                "EUR",
                dashed=("perfect_foresight",),
            )
        )
        qh_start = pd.Timestamp(ctx.cfg.market.quarter_hour_mtu_start)
        st.caption(
            f"Dashed: perfect foresight. The regime changes to 15-minute products on "
            f"{qh_start.date()}."
        )

    st.subheader("Intraday minus day-ahead spread (actual)")
    stats = ui.trading_file("strategy_b", "spread_statistics.csv")
    if stats is not None:
        ui.table(stats.set_index("year").round(3))
    data = ui.market("quarterhour", ("price_da", "id_aep"))
    if data is None or "id_aep" not in data:
        ui.missing("ID-AEP data", "data")
        return
    spread = (data["id_aep"] - data["price_da"]).dropna()
    if spread.empty:
        st.info("No intervals with both ID-AEP and day-ahead prices.")
        return
    years = sorted(set(pd.DatetimeIndex(spread.index).tz_convert(ctx.tz).year))
    year = st.select_slider("Year", years, value=years[-1])
    sel = spread[pd.DatetimeIndex(spread.index).tz_convert(ctx.tz).year == year]
    lo, hi = sel.quantile([0.005, 0.995])
    clipped = sel[(sel >= lo) & (sel <= hi)]
    ui.chart(
        charts.histogram(
            clipped,
            f"ID-AEP minus day-ahead, {year}, 15-minute intervals (central 99 %)",
            "EUR/MWh",
            markers={"mean": float(sel.mean())},
            bins=80,
        )
    )


def render() -> None:
    ctx = ui.context()
    ui.header(
        "Trading strategies",
        "Back-tests of the Phase 4 strategies on the test period, after exchange fees, "
        "bid-ask haircut and slippage.",
        ("simulated", "perfect_foresight"),
    )
    c = ctx.trading.costs
    st.caption(
        f"Costs per MWh and leg: fee {c.exchange_fee_eur_mwh}, bid-ask haircut "
        f"{c.bid_ask_haircut_eur_mwh}, intraday slippage {c.slippage_eur_mwh} EUR."
    )
    if (
        loaders.trading_file(ctx.paths, "strategy_a", "summary.csv") is None
        and loaders.trading_file(ctx.paths, "strategy_b", "summary.csv") is None
    ):
        ui.missing("strategy results", "trading")
        ui.footer()
        return
    tab_a, tab_b = st.tabs(["A: day-ahead shape trade", "B: intraday vs day-ahead"])
    with tab_a:
        _strategy_a()
    with tab_b:
        _strategy_b()
    ui.footer()
