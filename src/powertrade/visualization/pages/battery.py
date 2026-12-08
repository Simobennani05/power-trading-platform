"""Page 4: battery dispatch results and live re-optimisation of one day."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from typing import cast

import pandas as pd
import streamlit as st

from powertrade.optimization.battery import (
    BatteryParams,
    DispatchError,
    settle,
    solve_dispatch,
)
from powertrade.optimization.checker import ScheduleViolationError, assert_feasible
from powertrade.trading.experiment import battery_params, previous_day_forecast
from powertrade.visualization import charts, ui

MODE_NOTES = {
    "perfect_foresight": "realised prices (upper bound, not tradeable)",
    "forecast_daily": "day-D forecast, back to the target charge at day end",
    "rolling_horizon": "48 h window from the real charge, commits day D only",
    "greedy": "charge in the cheapest, discharge in the dearest forecast intervals",
}


def _local_days(index: pd.Index, tz: str) -> pd.Index:
    return pd.Index(pd.DatetimeIndex(index).tz_convert(tz).date)


def _complete_days(series: pd.Series, tz: str, step_min: int) -> list[dt.date]:
    """Local days whose every interval has a value (23, 24 or 25 hours)."""
    s = series.dropna()
    days = pd.DatetimeIndex(s.index).tz_convert(tz).date
    counts = pd.Series(1, index=days).groupby(level=0).size()
    out: list[dt.date] = []
    for day, n in zip(counts.index, counts.to_numpy(), strict=True):
        d = cast(dt.date, day)
        start = pd.Timestamp(d).tz_localize(tz)
        end = pd.Timestamp(d + dt.timedelta(days=1)).tz_localize(tz)
        if n == int((end - start).total_seconds() // 60 // step_min):
            out.append(d)
    return out


def _results() -> None:
    summary = ui.trading_file("battery", "summary.csv")
    if summary is None:
        ui.missing("battery dispatch results", "trading")
        return
    ui.table(summary.set_index(["study", "mode", "forecast"]).round(2))
    st.caption("Modes: " + "; ".join(f"**{k}**: {v}" for k, v in MODE_NOTES.items()) + ".")
    study = st.radio("Study", list(dict.fromkeys(summary["study"])), horizontal=True)
    prefix = "hourly" if study.startswith("hourly") else "quarterhour"
    curves = {}
    for row in summary[summary["study"] == study].itertuples():
        frame = ui.trading_file("battery", f"daily_{prefix}_{row.mode}_{row.forecast}.csv")
        if frame is not None:
            name = (
                "perfect_foresight"
                if row.mode == "perfect_foresight"
                else (f"{row.mode} / {row.forecast}")
            )
            curves[name] = frame.set_index(pd.to_datetime(frame["day"]))["pnl_eur"]
    if curves:
        ordered = {k: curves[k] for k in sorted(curves, key=lambda k: k == "perfect_foresight")}
        frame = pd.DataFrame(ordered).fillna(0.0).cumsum()
        ui.chart(
            charts.lines(
                frame,
                f"Cumulative battery P&L, {study}",
                "EUR",
                "EUR",
                dashed=("perfect_foresight",),
            )
        )


def _params_form(defaults: BatteryParams) -> BatteryParams | None:
    with st.form("battery_params"):
        c = st.columns(4)
        power = c[0].number_input("Power (MW)", 0.1, 1000.0, defaults.power_mw)
        energy = c[1].number_input("Energy (MWh)", 0.1, 4000.0, defaults.energy_mwh)
        eta = c[2].number_input(
            "Efficiency per direction", 0.5, 1.0, defaults.eta_charge, step=0.001, format="%.3f"
        )
        degr = c[3].number_input(
            "Degradation (EUR/MWh discharged)", 0.0, 200.0, defaults.degradation_eur_per_mwh
        )
        c = st.columns(4)
        soc_min = c[0].number_input("Min charge (share)", 0.0, 1.0, defaults.soc_min)
        soc_max = c[1].number_input("Max charge (share)", 0.0, 1.0, defaults.soc_max)
        target = c[2].number_input("Start and end charge (share)", 0.0, 1.0, defaults.soc_target)
        cycles = c[3].number_input(
            "Max cycles per day (0 = no limit)", 0.0, 10.0, defaults.max_cycles_per_day or 0.0
        )
        st.form_submit_button("Re-optimise")
    try:
        return replace(
            defaults,
            power_mw=power,
            energy_mwh=energy,
            eta_charge=eta,
            eta_discharge=eta,
            soc_min=soc_min,
            soc_max=soc_max,
            soc_target=target,
            max_cycles_per_day=cycles or None,
            degradation_eur_per_mwh=degr,
        )
    except ValueError as exc:
        st.error(f"Invalid parameters: {exc}")
        return None


def _live() -> None:
    ctx = ui.context()
    tz = ctx.tz
    st.markdown(
        "Pick a delivery day and battery parameters. The page solves the same mixed-integer "
        "programme as the back-test (HiGHS) for that day only: once on the realised prices "
        "(perfect foresight) and, where a forecast exists, on the forecast available at "
        "D-1 12:00, settled at the realised prices. Each schedule passes the independent "
        "feasibility check."
    )
    qh_start = ctx.cfg.market.quarter_hour_mtu_start
    resolution = st.radio(
        "Products",
        ["hourly (before 15-minute auction)", "15-minute"],
        horizontal=True,
    )
    hourly = resolution.startswith("hourly")
    data = ui.market("hour" if hourly else "quarterhour", ("price_da",))
    if data is None:
        ui.missing("processed market data", "data")
        return
    actual = data["price_da"]
    idx_local = pd.DatetimeIndex(actual.index).tz_convert(tz)
    actual = actual[(idx_local.date < qh_start) if hourly else (idx_local.date >= qh_start)]
    days = _complete_days(actual, tz, 60 if hourly else 15)
    if not days:
        st.info("No complete delivery day in this regime.")
        return

    forecasts: dict[str, pd.Series] = {}
    if hourly:
        preds = ui.trading_predictions()
        if preds is not None:
            for m in [c for c in ctx.trading.forecasts.models if c in preds]:
                forecasts[m] = preds[m]
    else:
        forecasts["naive_d1"] = previous_day_forecast(actual, tz)
        forecasts.update(ui.quarter_hour_forecasts())
    fc_days = set()
    for f in forecasts.values():
        fc_days |= set(_complete_days(f, tz, 60 if hourly else 15))
    default_day = max(fc_days & set(days)) if fc_days & set(days) else days[-1]
    day = st.date_input("Delivery day", default_day, min_value=days[0], max_value=days[-1])
    if not isinstance(day, dt.date) or day not in set(days):
        st.warning("Prices for this day are incomplete; pick another day.")
        return
    defaults = battery_params(ctx.trading)
    params = _params_form(defaults)
    if params is None:
        return

    real = actual[_local_days(actual.index, tz) == day]
    target = params.energy_mwh * params.soc_target
    runs: dict[str, pd.Series] = {"perfect_foresight": real}
    for name, f in forecasts.items():
        day_fc = f.reindex(real.index)
        if not day_fc.isna().any():
            runs[name] = day_fc
    if len(runs) == 1:
        st.caption(
            "No forecast for this day in the saved results; only the perfect-foresight "
            "schedule is shown."
        )
    rows, schedules = [], {}
    for name, prices in runs.items():
        try:
            sched = solve_dispatch(
                prices, params, target, terminal_energy_mwh=target, tz=tz, time_limit_s=20.0
            )
            assert_feasible(sched, params, target, tz)
        except (DispatchError, ScheduleViolationError, ValueError) as exc:
            st.error(f"{name}: {exc}")
            continue
        outcome = settle(sched, real, params)
        schedules[name] = sched.assign(
            actual_price=real.to_numpy(), decision_price=prices.to_numpy()
        )
        rows.append({"schedule from": name, **outcome})
    if not rows:
        return
    table = pd.DataFrame(rows).set_index("schedule from")
    if "perfect_foresight" in table.index:
        pf = float(table["pnl_eur"].loc["perfect_foresight"])
        table["share_of_perfect_foresight"] = table["pnl_eur"] / pf if pf > 0 else float("nan")
    ui.table(table.round(3))
    st.caption(
        "P&L = revenue at realised prices minus degradation cost and exchange fees. "
        "Perfect foresight is "
        "an upper bound that no trader could have achieved."
    )
    choice = st.selectbox("Show schedule", list(schedules))
    label = "perfect foresight" if choice == "perfect_foresight" else f"forecast {choice}"
    ui.chart(charts.battery_schedule(schedules[choice], tz, f"{day}: schedule from {label}"))


def render() -> None:
    ui.header(
        "Battery dispatch",
        "A stand-alone battery trading the day-ahead auction. Mixed-integer dispatch "
        "with efficiency losses, charge limits, a daily cycle limit and degradation cost.",
        ("simulated", "perfect_foresight"),
    )
    tab_res, tab_live = st.tabs(["Back-test results", "Re-optimise one day"])
    with tab_res:
        _results()
    with tab_live:
        _live()
    ui.footer()
