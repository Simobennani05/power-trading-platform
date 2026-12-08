"""Page 5: unified back-test and risk report (Phase 5 outputs)."""

from __future__ import annotations

import streamlit as st

from powertrade.visualization import charts, ui

SEASONS = ["winter", "spring", "summer", "autumn"]
METRIC_COLUMNS = [
    "label",
    "days",
    "total_pnl_eur",
    "annualised_pnl_eur",
    "sharpe",
    "sharpe_monthly",
    "sortino",
    "var_95_eur",
    "es_95_eur",
    "max_drawdown_eur",
    "calmar",
    "win_rate",
    "profit_factor",
    "worst_day_eur",
    "annual_return_pct",
    "eur_per_mw_year",
    "capital_charge_coverage",
]


def render() -> None:
    ctx = ui.context()
    ui.header(
        "Back-test and risk",
        "All strategies through one point-in-time engine: each decision sees only data "
        "published before D-1 12:00. Daily P&L after costs.",
        ("simulated", "perfect_foresight"),
    )
    metrics = ui.backtest_file("metrics.csv")
    daily = ui.backtest_daily()
    if metrics is None or daily is None:
        ui.missing("back-test results", "backtest")
        ui.footer()
        return

    studies = list(dict.fromkeys(metrics["study"]))
    study = st.radio(
        "Period",
        studies,
        horizontal=True,
        format_func=lambda s: {
            "main": "hourly products, 2024-01 to 2025-09",
            "quarter_hour": "15-minute products, from 2025-10",
        }.get(s, s),
    )
    m = metrics[metrics["study"] == study].set_index("strategy")
    ui.table(m[[c for c in METRIC_COLUMNS if c in m]].round(3))
    capex = ctx.backtest.battery_capex_eur_per_kwh
    st.caption(
        "Sharpe and Sortino from daily P&L, annualised with the square root of 365; daily "
        "P&L is seasonal and autocorrelated, so this overstates them. Monthly Sharpe uses "
        "calendar-month totals. For the battery, EUR per MW and year and the share of the "
        "yearly capital charge covered (before operating costs) are the better guide. VaR and "
        "expected shortfall are daily losses (positive = loss), historical. Max drawdown is "
        "measured from zero."
        + (
            f" Annual return for the battery is on an assumed capex of {capex:,.0f} EUR/kWh."
            if capex
            else ""
        )
    )

    d = daily[daily["study"] == study]
    tradeable = [s for s in m.index if m.loc[s, "label"] == "tradeable" and s != "do_nothing"]
    ranked = sorted(tradeable, key=lambda s: -float(m.loc[s, "total_pnl_eur"]))
    choice = st.multiselect(
        "Strategies to compare", list(m.index), default=ranked[:3], max_selections=4
    )
    if choice:
        pnl = d.pivot_table(index="day", columns="strategy", values="pnl_eur")[choice]
        pnl = pnl.fillna(0.0)
        pf = tuple(s for s in choice if m.loc[s, "label"] == "perfect_foresight")
        ui.chart(charts.lines(pnl.cumsum(), "Cumulative P&L", "EUR", "EUR", dashed=pf))
        if pf:
            st.caption("Dashed: perfect foresight, an upper bound.")
        ui.chart(charts.drawdown(pnl, "Drawdown from the running peak"))

    st.subheader("One strategy in detail")
    one = st.selectbox(
        "Strategy", list(m.index), index=list(m.index).index(ranked[0]) if ranked else 0
    )
    s = d[d["strategy"] == one].set_index("day")["pnl_eur"]
    row = m.loc[one]
    markers = {"VaR 95 %": -float(row["var_95_eur"]), "VaR 99 %": -float(row["var_99_eur"])}
    ui.chart(charts.histogram(s, f"Daily P&L distribution, {one}", "EUR per day", markers))
    left, right = st.columns(2)
    with left:
        by_year = ui.backtest_file("metrics_by_year.csv")
        if by_year is not None:
            y = by_year[(by_year["study"] == study) & (by_year["strategy"] == one)]
            st.markdown("**By year**")
            ui.table(
                y.set_index("period")[
                    ["days", "total_pnl_eur", "sharpe", "max_drawdown_eur", "worst_day_eur"]
                ].round(2)
            )
    with right:
        worst = ui.backtest_file("worst_days.csv")
        if worst is not None:
            w = worst[(worst["study"] == study) & (worst["strategy"] == one)]
            st.markdown("**Worst days**")
            ui.table(w[["day", "pnl_eur"]].round(2), hide_index=True)
    exposure = ui.backtest_file("exposure_profile.csv")
    if exposure is not None:
        e = exposure[(exposure["study"] == study) & (exposure["strategy"] == one)]
        if not e.empty:
            matrix = e.pivot_table(index="season", columns="hour", values="mean_mw")
            matrix = matrix.reindex([x for x in SEASONS if x in matrix.index])
            ui.chart(
                charts.heatmap(
                    matrix,
                    f"Mean position by season and local hour, {one} (MW, positive = long)",
                    "MW",
                    diverging=True,
                    height=300,
                )
            )
    skipped = ui.backtest_file("skipped_days.csv")
    if skipped is not None and not skipped.empty:
        with st.expander(f"Skipped days ({len(skipped)})"):
            ui.table(skipped, hide_index=True)
    ui.footer()
