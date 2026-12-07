"""Page 6: data quality, assumptions and methodology."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from powertrade.visualization import loaders, theme, ui

STATUS_ICON = {"ok": "✅ ok", "warning": "⚠️ warning", "error": "⛔ error"}

METHOD = """
**Point-in-time rule.** Every decision for delivery day D is taken at D-1 12:00
Europe/Berlin, the day-ahead gate closure, and may only use data published by then.
The publication times assumed per series are listed below.

**Labels.** *Actual* is published market data. *Forecast* is out-of-sample
(walk-forward, monthly refits). *Simulated* is a strategy result from forecasts,
settled at realised prices after costs. *Perfect foresight* uses realised prices as
the signal: it is an upper bound and cannot be traded.

**Gaps.** Missing values are never filled for results. A day without complete
prices or forecasts is skipped and listed.

**Limits.** ID-AEP is an index of continuous intraday trades, not an executable
price. Market impact of the simulated volumes is not modelled. Day-ahead wind and
solar forecasts are not used by default because they are published after gate
closure.
"""


def render() -> None:
    ctx = ui.context()
    ui.header(
        "Data quality and methodology",
        "How the data was checked and which assumptions every result rests on.",
    )
    for resolution in ("hour", "quarterhour"):
        q = loaders.quality(ctx.paths, resolution)
        st.subheader(f"Data quality, {resolution}")
        if q is None:
            ui.missing(f"quality report for {resolution}", "data")
            continue
        q = q.copy()
        if "status" in q:
            q["status"] = q["status"].map(lambda s: STATUS_ICON.get(s, s))
        ui.table(q, hide_index=True)

    st.subheader("Methodology")
    st.markdown(METHOD)
    rules = pd.DataFrame(
        {
            "series": list(ctx.cfg.series),
            "description": [s.description for s in ctx.cfg.series.values()],
            "nature": [s.nature for s in ctx.cfg.series.values()],
            "public from": [_rule(ctx, s.availability) for s in ctx.cfg.series.values()],
        }
    )
    ui.table(rules, hide_index=True)

    st.subheader("Assumptions in use")
    left, right = st.columns(2)
    with left:
        st.markdown("**Costs and strategies** (`config/trading.yaml`)")
        st.json(
            {
                "costs": ctx.trading.costs.model_dump(),
                "strategy_a": ctx.trading.strategy_a.model_dump(),
                "strategy_b": ctx.trading.strategy_b.model_dump(),
            },
            expanded=False,
        )
    with right:
        st.markdown("**Battery** (`config/trading.yaml`) and capex (`config/backtest.yaml`)")
        st.json(
            {
                **ctx.trading.battery.model_dump(),
                "capex_eur_per_kwh": ctx.backtest.battery_capex_eur_per_kwh,
            },
            expanded=False,
        )
    m = ctx.cfg.market
    st.caption(
        f"Bidding zone {m.bidding_zone}, timezone {m.timezone}, 15-minute day-ahead "
        f"products from {m.quarter_hour_mtu_start}. Plausibility envelope "
        f"{m.price_floor_eur_mwh:,.0f} to {m.price_cap_eur_mwh:,.0f} EUR/MWh "
        "(flagged, never clipped)."
    )

    skipped = ui.backtest_file("skipped_days.csv")
    if skipped is not None:
        st.subheader("Days skipped by the back-test")
        if skipped.empty:
            st.caption("None.")
        else:
            counts = skipped.groupby(["study", "strategy", "reason"]).size()
            ui.table(counts.rename("days").reset_index(), hide_index=True)

    st.subheader("Sources")
    st.markdown(theme.ATTRIBUTION)
    ui.footer()


def _rule(ctx: ui.Context, name: str) -> str:
    rule = ctx.cfg.availability_rules.get(name)
    if rule is None:
        return name
    offset = rule.offset_days
    day = "D" if offset == 0 else f"D{offset:+d}"
    return f"{day} {rule.time.strftime('%H:%M')}"
