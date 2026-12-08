"""Page 2: forecast accuracy and model monitoring (Phase 3 outputs)."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from powertrade.visualization import charts, loaders, ui

TASK_NOTES = {
    "day_ahead": "Tradeable: drives Strategy A and the battery for hourly products.",
    "day_ahead_qh": "Tradeable: drives the battery for 15-minute products (from 2025-10-01). "
    "Forecast = hourly level + intra-hour shape.",
}


def _rolling_mae(preds: pd.DataFrame, models: list[str], tz: str, days: int) -> pd.DataFrame:
    local = pd.DatetimeIndex(preds.index).tz_convert(tz)
    err = preds[models].sub(preds["actual"], axis=0).abs()
    daily = err.groupby(local.date).mean()
    daily.index = pd.to_datetime(daily.index)
    return daily.rolling(days, min_periods=days // 2).mean()


def render() -> None:
    ctx = ui.context()
    ui.header(
        "Forecasting and model monitoring",
        "Out-of-sample accuracy of the price models: walk-forward with monthly refits. "
        "Hourly tasks: validation 2023, test 2024-01-01 to 2025-09-30. 15-minute task "
        "(`day_ahead_qh`): validation November and December 2025, test from 2026-01-01.",
        ("actual", "forecast"),
    )
    tasks = loaders.forecast_tasks(ctx.paths)
    if not tasks:
        ui.missing("forecasting results", "forecast")
        ui.footer()
        return
    task = st.selectbox(
        "Task", tasks, index=tasks.index("day_ahead") if "day_ahead" in tasks else 0
    )
    run = loaders.forecast_run(ctx.paths, task)
    if run and run.get("description"):
        st.markdown(f"**{task}**: {run['description']}")
    if task in TASK_NOTES:
        st.caption(TASK_NOTES[task])

    metrics = ui.forecast_file(task, "metrics.csv")
    if metrics is None:
        ui.missing(f"metrics for {task}", "forecast")
        ui.footer()
        return
    period = st.radio("Period", ["test", "validation"], horizontal=True)
    m = metrics[metrics["period"] == period].set_index("model").drop(columns=["task", "period"])
    m = m.sort_values("mae")
    ui.table(m.round(3))
    st.caption(
        "rMAE: MAE relative to the seasonal-naive forecast (below 1 is better). "
        "Directional accuracy: share of hours whose change from the previous hour "
        "has the right sign."
    )
    models = list(m.index)
    ui.chart(charts.bars(m["mae"], f"Mean absolute error, {period} period", "EUR/MWh", "EUR/MWh"))

    st.subheader("Monitoring")
    monthly = ui.forecast_file(task, "monthly_mae.csv")
    preds = ui.forecast_file(task, "predictions.parquet")
    shown = st.multiselect(
        "Models",
        models,
        default=models[: min(3, len(models))],
        help="Up to four models keep the lines readable.",
        max_selections=4,
    )
    if monthly is not None and shown:
        mm = monthly.set_index("month")[[c for c in shown if c in monthly]]
        mm.index = pd.to_datetime(mm.index)
        ui.chart(charts.lines(mm, "Monthly MAE (validation and test)", "EUR/MWh", "EUR/MWh"))
    if preds is not None and shown:
        roll = _rolling_mae(preds, shown, ctx.tz, 30)
        ui.chart(charts.lines(roll, "Rolling 30-day MAE", "EUR/MWh", "EUR/MWh", 320))

        local_days = pd.DatetimeIndex(preds.index).tz_convert(ctx.tz).date
        first, last = local_days.min(), local_days.max()
        start = st.date_input(
            "Week starting",
            max(first, last - dt.timedelta(days=6)),
            min_value=first,
            max_value=last,
        )
        if isinstance(start, dt.date):
            mask = (local_days >= start) & (local_days < start + dt.timedelta(days=7))
            week = preds.loc[mask, ["actual", *shown[:2]]].copy()
            week.index = pd.DatetimeIndex(week.index).tz_convert(ctx.tz)
            ui.chart(
                charts.lines(
                    week,
                    "Actual price and forecasts (first two models chosen)",
                    "EUR/MWh",
                    "EUR/MWh",
                )
            )
    elif preds is None:
        ui.missing(f"predictions for {task}", "forecast")

    dm = ui.forecast_file(task, "dm_test.csv")
    if dm is not None and not dm.empty:
        st.subheader("Diebold-Mariano test (test period, daily absolute errors)")
        stat = dm.pivot(index="model_1", columns="model_2", values="dm_stat")
        ui.chart(
            charts.heatmap(
                stat,
                "DM statistic: row model against column model",
                "DM statistic",
                diverging=True,
                height=360,
            )
        )
        st.caption(
            "Negative (red): the row model has smaller errors than the column model. "
            "|DM| above 1.96 is significant at 5 % (two-sided)."
        )
        with st.expander("p-values"):
            ui.table(dm.pivot(index="model_1", columns="model_2", values="p_value").round(4))

    shape = ui.forecast_file(task, "shape_metrics.csv")
    if shape is not None and not shape.empty:
        st.subheader("Intra-hour shape alone")
        ui.table(shape.pivot(index="shape", columns="period", values="mae").round(3))
        st.caption(
            "MAE (EUR/MWh) of each quarter-hour's deviation from its hourly mean. "
            "zero: flat hour; naive: D-1 deviation; mean_7d: mean D-1..D-7 "
            "deviation; ml: the shape model."
        )

    imp = ui.forecast_file(task, "feature_importance.csv")
    if imp is not None and not imp.empty:
        st.subheader("Feature importance")
        options = sorted({f"{a} ({b})" for a, b in zip(imp["model"], imp["kind"], strict=True)})
        choice = st.selectbox("Model and importance type", options)
        name, kind = choice.rsplit(" (", 1)
        sel = imp[(imp["model"] == name) & (imp["kind"] == kind.rstrip(")"))]
        top = sel.set_index("feature")["value"].sort_values(ascending=False).head(20)
        ui.chart(
            charts.bars(
                top, f"Top 20 features, {choice}", "importance", horizontal=True, height=520
            )
        )
    if run:
        with st.expander("Run metadata"):
            st.json(run, expanded=False)
    ui.footer()
