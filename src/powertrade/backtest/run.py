"""Run every strategy on the unified engine and write the risk report.

``python -m powertrade.backtest.run`` needs the processed data and
``reports/forecasting/day_ahead/predictions.parquet``. Outputs go to
``reports/backtest/``:

* ``daily_pnl.parquet``: one row per strategy and day
* ``metrics.csv``: risk metrics per strategy and study period
* ``metrics_by_year.csv``, ``worst_days.csv``, ``exposure_profile.csv``
* ``report.md``: the performance report
* ``skipped_days.csv``: days a strategy could not trade, with the reason
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict

from powertrade.backtest.engine import BacktestResult, Strategy, run_backtest
from powertrade.backtest.market import MarketData
from powertrade.backtest.strategies import BatteryDispatch, DoNothing, ShapeTrade, SpreadTrade
from powertrade.config import PlatformConfig, load_config, resolve_path
from powertrade.config.loader import PROJECT_ROOT
from powertrade.data.availability import day_ahead_decision_time
from powertrade.data.data_loader import load_market_data
from powertrade.data.timeutils import last_complete_day as _last_complete_day
from powertrade.risk.metrics import annuity_factor, by_period, exposure_profile, risk_metrics
from powertrade.trading.experiment import (
    TradingConfig,
    battery_params,
    load_trading_config,
    quarter_hour_forecasts,
)
from powertrade.trading.strategy_a import ShapeTradeParams, day_list
from powertrade.trading.strategy_b import SpreadTradeParams

logger = logging.getLogger("powertrade.backtest")

DEFAULT_BACKTEST_CONFIG = PROJECT_ROOT / "config" / "backtest.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BacktestPeriods(_Strict):
    main_start: dt.date
    main_end: dt.date
    quarter_hour_start: dt.date
    quarter_hour_end: dt.date | None = None
    # First test day of the 15-minute forecast: the same-day comparison is also
    # reported from here, so that no validation month enters it.
    quarter_hour_test_start: dt.date | None = None


class ReportConfig(_Strict):
    worst_days: int = 10


class CapitalChargeConfig(_Strict):
    """Yearly cost of the battery's capex as an annuity (assumptions, not quotes)."""

    wacc: float = 0.07
    lifetime_years: float = 15.0
    # Grid reported next to the base case: every WACC x every lifetime.
    wacc_grid: list[float] = [0.05, 0.07, 0.09]
    lifetime_grid: list[float] = [10.0, 15.0, 20.0]


class SensitivityConfig(_Strict):
    """Cost assumptions re-run around the base case (labelled ``cost_sensitivity``)."""

    battery_degradation_eur_per_mwh: list[float] = []
    battery_cost_per_leg_eur_mwh: list[float] = []
    strategy_b_slippage_eur_mwh: list[float] = []


class BacktestConfig(_Strict):
    periods: BacktestPeriods
    battery_capex_eur_per_kwh: float | None = None
    capital_charge: CapitalChargeConfig = CapitalChargeConfig()
    sensitivity: SensitivityConfig = SensitivityConfig()
    report: ReportConfig = ReportConfig()

    def annual_capital_charge(self, capex_eur: float | None) -> float | None:
        if capex_eur is None:
            return None
        cc = self.capital_charge
        return capex_eur * annuity_factor(cc.wacc, cc.lifetime_years)


def load_backtest_config(path: str | Path | None = None) -> BacktestConfig:
    with open(path or DEFAULT_BACKTEST_CONFIG, encoding="utf-8") as fh:
        return BacktestConfig.model_validate(yaml.safe_load(fh))


@dataclass
class Job:
    strategy: Strategy
    study: str
    days: list[dt.date]
    family: str
    capital_eur: float | None = None
    label: str | None = None  # default: perfect_foresight or tradeable
    capacity_mw: float | None = None
    annual_capital_charge_eur: float | None = None


def build_market(
    cfg: PlatformConfig,
    hourly: pd.DataFrame,
    qh: pd.DataFrame,
    preds: pd.DataFrame,
    qh_forecasts: dict[str, pd.Series] | None = None,
) -> MarketData:
    """All series with their publication instants."""
    market = MarketData(tz=cfg.market.timezone)
    market.add_with_rule("price_da_h", hourly["price_da"].dropna(), "day_ahead_auction", cfg)
    market.add_with_rule("price_da_q", qh["price_da"].dropna(), "day_ahead_auction", cfg)
    if "load_forecast" in qh:
        market.add_with_rule(
            "load_forecast_q", qh["load_forecast"].dropna(), "load_forecast_da", cfg
        )
    if "id_aep" in qh:
        market.add_with_rule("id_aep_q", qh["id_aep"].dropna(), "intraday_index", cfg)
    origin = pd.DatetimeIndex(pd.to_datetime(preds["origin_utc"], utc=True))
    for col in preds.columns:
        if col in {"actual", "reference", "origin_utc", "period"}:
            continue
        ok = preds[col].notna().to_numpy()
        market.add(f"fc:{col}", preds[col][ok], origin[ok])
    # 15-minute model forecasts: public at gate closure of the day before delivery.
    for name, series in (qh_forecasts or {}).items():
        days = pd.DatetimeIndex(series.index).tz_convert(cfg.market.timezone).date
        origins = pd.DatetimeIndex([day_ahead_decision_time(d, cfg.market.timezone) for d in days])
        market.add(f"fc:{name}", series, origins)
    return market


def last_complete_day(series: pd.Series, tz: str) -> dt.date:
    """Last local day with every quarter-hour present (the rule all studies share)."""
    return _last_complete_day(series, 15, tz)


def build_jobs(
    cfg: PlatformConfig,
    tcfg: TradingConfig,
    bcfg: BacktestConfig,
    qh: pd.DataFrame,
    models: list[str],
    qh_models: list[str] | None = None,
) -> list[Job]:
    tz = cfg.market.timezone
    p = bcfg.periods
    main_days = day_list(p.main_start, p.main_end)
    qh_end = p.quarter_hour_end or last_complete_day(qh["price_da"], tz) + dt.timedelta(days=1)
    qh_days = day_list(p.quarter_hour_start, qh_end)
    costs = tcfg.costs
    a = ShapeTradeParams(**tcfg.strategy_a.model_dump())
    sb = tcfg.strategy_b
    b = SpreadTradeParams(threshold_eur_mwh=sb.threshold_eur_mwh, position_mw=sb.position_mw)
    bat = battery_params(tcfg)
    capex = (
        bcfg.battery_capex_eur_per_kwh * bat.energy_mwh * 1000
        if bcfg.battery_capex_eur_per_kwh
        else None
    )
    charge = bcfg.annual_capital_charge(capex)

    def asset_job(
        strategy: Strategy, study: str, days: list[dt.date], family: str, label: str | None = None
    ) -> Job:
        return Job(
            strategy,
            study,
            days,
            family,
            capex,
            label,
            capacity_mw=bat.power_mw,
            annual_capital_charge_eur=charge,
        )

    sens = bcfg.sensitivity
    primary = tcfg.forecasts.primary
    jobs: list[Job] = [Job(DoNothing(), "main", main_days, "benchmark")]
    for m in models:
        jobs.append(Job(ShapeTrade(f"A_{m}", f"fc:{m}", a, costs), "main", main_days, "A"))
    jobs.append(
        Job(
            ShapeTrade("A_perfect_foresight", "price_da_h", a, costs, perfect_foresight=True),
            "main",
            main_days,
            "A",
        )
    )
    if "id_aep" in qh and qh["id_aep"].notna().any():
        qh_start = cfg.market.quarter_hour_mtu_start
        for model, pf in (("seasonal_mean", False), ("ridge", False), ("actual", True)):
            name = "B_perfect_foresight" if pf else f"B_{model}"
            for study, days in (("main", main_days), ("quarter_hour", qh_days)):
                strat = SpreadTrade(
                    name,
                    model,
                    b,
                    costs,
                    qh_start,
                    sb.ridge_alpha,
                    sb.min_train_days,
                    perfect_foresight=pf,
                )
                jobs.append(Job(strat, study, days, "B"))
        envelope = (cfg.market.price_floor_eur_mwh, cfg.market.price_cap_eur_mwh)
        for model in ("seasonal_mean", "ridge"):
            for study, days in (("main", main_days), ("quarter_hour", qh_days)):
                strat = SpreadTrade(
                    f"B_{model}_ex_flagged",
                    model,
                    b,
                    costs,
                    qh_start,
                    sb.ridge_alpha,
                    sb.min_train_days,
                    exclude_outside=envelope,
                )
                jobs.append(Job(strat, study, days, "B_sensitivity", label="sensitivity"))
        for slip in sens.strategy_b_slippage_eur_mwh:
            slip_costs = costs.model_copy(update={"slippage_eur_mwh": slip})
            for study, days in (("main", main_days), ("quarter_hour", qh_days)):
                strat = SpreadTrade(
                    f"B_ridge_slippage_{slip:g}",
                    "ridge",
                    b,
                    slip_costs,
                    qh_start,
                    sb.ridge_alpha,
                    sb.min_train_days,
                )
                jobs.append(Job(strat, study, days, "B_cost", label="cost_sensitivity"))
    battery_main = [
        ("perfect_foresight", "price_da_h"),
        ("perfect_foresight_rolling", "price_da_h"),
        ("forecast_daily", f"fc:{primary}"),
        ("rolling_horizon", f"fc:{primary}"),
        ("greedy", f"fc:{primary}"),
    ] + [("forecast_daily", f"fc:{m}") for m in models if m != primary]
    for mode, signal in battery_main:
        label = signal.removeprefix("fc:") if not mode.startswith("perfect") else "actual"
        jobs.append(
            asset_job(
                BatteryDispatch(f"BESS_{mode}_{label}", mode, bat, signal),
                "main",
                main_days,
                "battery",
            )
        )
    sens_params = [
        (f"degradation_{v:g}", replace(bat, degradation_eur_per_mwh=v))
        for v in sens.battery_degradation_eur_per_mwh
    ] + [
        (f"cost_per_leg_{v:g}", replace(bat, trading_fee_eur_per_mwh=v))
        for v in sens.battery_cost_per_leg_eur_mwh
    ]
    for tag, params in sens_params:
        name = f"BESS_forecast_daily_{primary}_{tag}"
        sens_battery = BatteryDispatch(name, "forecast_daily", params, f"fc:{primary}")
        jobs.append(asset_job(sens_battery, "main", main_days, "battery_cost", "cost_sensitivity"))
    battery_qh = [
        ("perfect_foresight", "price_da_q", "actual"),
        ("perfect_foresight_rolling", "price_da_q", "actual"),
        ("forecast_daily", "naive_d1", "naive_d1"),
        ("rolling_horizon", "naive_d1", "naive_d1"),
        ("greedy", "naive_d1", "naive_d1"),
    ]
    qh_models = qh_models or []
    qh_primary = f"qh_{tcfg.forecasts.quarter_hour_primary}"
    for name in qh_models:
        modes = (
            ("forecast_daily", "rolling_horizon", "greedy")
            if name == qh_primary
            else ("forecast_daily",)
        )
        battery_qh += [(mode, f"fc:{name}", name) for mode in modes]
    for mode, signal, label in battery_qh:
        battery = BatteryDispatch(f"BESS_{mode}_{label}", mode, bat, signal, "price_da_q", 15)
        jobs.append(asset_job(battery, "quarter_hour", qh_days, "battery"))
    return jobs


def markdown_table(frame: pd.DataFrame) -> str:
    """GitHub-flavoured Markdown table (no extra dependency)."""

    def fmt(v: object) -> str:
        if isinstance(v, float):
            return "" if pd.isna(v) else f"{v:,.2f}"
        return str(v)

    header = "| " + " | ".join(map(str, frame.columns)) + " |"
    sep = "|" + "|".join("---" for _ in frame.columns) + "|"
    rows = ["| " + " | ".join(fmt(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([header, sep, *rows])


def _matching_bound(strategy: str, bounds: list[str]) -> str | None:
    """Perfect-foresight run that bounds ``strategy``.

    Rolling-horizon dispatch may carry energy across days, so it is compared
    with the rolling perfect-foresight run; every other strategy with the run
    that returns to its start state each night.
    """
    rolling = [b for b in bounds if "rolling" in b]
    daily = [b for b in bounds if "rolling" not in b]
    if "rolling_horizon" in strategy and rolling:
        return rolling[0]
    if strategy in bounds:
        return strategy
    return daily[0] if daily else None


def common_day_comparison(
    daily: pd.DataFrame, start: dt.date | None = None, study_suffix: str = ""
) -> pd.DataFrame:
    """Total P&L of each strategy on the days every strategy of its family traded.

    Strategies of one family can skip different days (for example a forecast
    that starts later); comparing totals over different days would mislead.
    ``share_of_perfect_foresight`` divides by the perfect-foresight run named in
    ``bound`` (see :func:`_matching_bound`), on the same days. ``start`` keeps
    only days on or after it (for example a forecast's test period).
    """
    rows = []
    if start is not None:
        daily = daily[pd.to_datetime(daily["day"]).dt.date >= start]
    for (study, family), part in daily.groupby(["study", "family"]):
        pnl = part.pivot_table(index="day", columns="strategy", values="pnl_eur")
        if pnl.shape[1] < 2:
            continue
        common = pnl.dropna()
        bounds = sorted(part.loc[part["label"] == "perfect_foresight", "strategy"].unique())
        for strategy in pnl.columns:
            total = float(common[strategy].sum())
            bound = _matching_bound(strategy, bounds)
            bound_total = float(common[bound].sum()) if bound else float("nan")
            rows.append(
                {
                    "study": f"{study}{study_suffix}",
                    "family": family,
                    "strategy": strategy,
                    "common_days": len(common),
                    "first_day": common.index.min().date() if len(common) else None,
                    "total_pnl_eur": total,
                    "bound": bound,
                    "share_of_perfect_foresight": total / bound_total
                    if bound_total > 0
                    else float("nan"),
                }
            )
    return pd.DataFrame(rows)


def capital_coverage_grid(
    metrics: pd.DataFrame, capex_eur: float | None, cc: CapitalChargeConfig
) -> pd.DataFrame:
    """Share of the yearly capital charge each tradeable battery run covers.

    One row per run, one column per WACC and lifetime. The P&L is before
    operating costs, grid fees, taxes and balancing, so the shares are an upper
    bound on what the trading result pays back.
    """
    if not capex_eur or metrics.empty or "annualised_pnl_eur" not in metrics:
        return pd.DataFrame()
    rows = metrics[(metrics["family"] == "battery") & (metrics["label"] == "tradeable")]
    if rows.empty:
        return pd.DataFrame()
    grid = rows[["study", "strategy", "annualised_pnl_eur"]].copy()
    for rate in cc.wacc_grid:
        for years in cc.lifetime_grid:
            charge = capex_eur * annuity_factor(rate, years)
            grid[f"{rate:.0%} / {years:g}y"] = grid["annualised_pnl_eur"] / charge
    return grid.reset_index(drop=True)


def write_report(
    out: Path,
    metrics: pd.DataFrame,
    tcfg: TradingConfig,
    bcfg: BacktestConfig,
    skipped: pd.DataFrame,
    common: pd.DataFrame | None = None,
    coverage: pd.DataFrame | None = None,
) -> None:
    cols = [
        "study",
        "family",
        "strategy",
        "label",
        "days",
        "total_pnl_eur",
        "pnl_ex_worst5_eur",
        "mean_daily_pnl_eur",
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
    table = metrics[[c for c in cols if c in metrics]].copy()
    num = table.select_dtypes("number").columns
    table[num] = table[num].round(2)
    cc = bcfg.capital_charge
    lines = [
        "# Backtest and risk report",
        "",
        "All results come from the unified engine: decisions at D-1 12:00 Europe/Berlin "
        "from a point-in-time view of the data, settlement at realised prices. Rows "
        "labelled `perfect_foresight` decide with realised prices and are non-tradeable "
        "upper bounds. Rows labelled `sensitivity` (family `B_sensitivity`) settle nothing "
        "in quarter-hours whose day-ahead price or ID-AEP lies outside the validation "
        "envelope; they use settlement prices to do so and are not tradeable. Rows "
        "labelled `cost_sensitivity` (families `battery_cost` and `B_cost`) repeat a base "
        "run with one cost assumption changed.",
        "",
        "## Assumptions",
        "",
        f"* Costs (EUR/MWh): exchange fee {tcfg.costs.exchange_fee_eur_mwh}, bid-ask haircut "
        f"{tcfg.costs.bid_ask_haircut_eur_mwh}, intraday slippage {tcfg.costs.slippage_eur_mwh}.",
        f"* Battery: {tcfg.battery.power_mw} MW / {tcfg.battery.energy_mwh} MWh, round-trip "
        f"efficiency {tcfg.battery.eta_charge * tcfg.battery.eta_discharge:.2f}, degradation "
        f"{tcfg.battery.degradation_eur_per_mwh} EUR/MWh discharged, "
        f"max {tcfg.battery.max_cycles_per_day} cycles/day.",
        f"* Battery return base: {bcfg.battery_capex_eur_per_kwh} EUR/kWh capex "
        "(Fraunhofer ISE LCOE study 2024, Table 1, midpoint of 400-600 EUR/kWh).",
        f"* Battery day-ahead cost per MWh charged or discharged: {tcfg.costs.per_leg} "
        "EUR/MWh (exchange fee plus bid-ask haircut, the same as the strategies).",
        f"* Capital charge: capex x annuity factor at {cc.wacc:.0%} WACC over "
        f"{cc.lifetime_years:g} years ({annuity_factor(cc.wacc, cc.lifetime_years):.1%} "
        "of capex a year). `capital_charge_coverage` is annualised P&L divided by it; "
        "the P&L is before operating costs, grid fees, taxes and balancing.",
        "* Sharpe and Sortino: annualised daily ratios (x sqrt(365)). Daily P&L is "
        "seasonal and autocorrelated, so this scaling overstates them; "
        "`sharpe_monthly` uses calendar-month totals x sqrt(12) (NaN below 12 months). "
        "VaR and ES: historical, daily, positive numbers are losses.",
        "",
        "## Metrics",
        "",
        markdown_table(table),
        "",
        "## Same-day comparison",
        "",
        "Totals over the days on which every strategy of a family traded, so that "
        "strategies with different skipped days compare on equal terms. Each share "
        "divides by the perfect-foresight run in `bound`: rolling horizon by the "
        "rolling perfect-foresight run, other modes by the run that returns to its "
        "start state every night. Study `quarter_hour_test` repeats the 15-minute "
        "comparison from the 15-minute forecast's first test day.",
        "",
        markdown_table(common.round(4)) if common is not None and len(common) else "None.",
        "",
        "## Capital-charge coverage",
        "",
        "Annualised P&L of each tradeable battery run divided by the yearly capital "
        "charge, for each WACC / lifetime pair. 1.0 means the trading P&L just pays "
        "the capital cost, before any operating cost.",
        "",
        markdown_table(coverage.round(3)) if coverage is not None and len(coverage) else "None.",
        "",
        "## Skipped days",
        "",
        (
            markdown_table(
                skipped.groupby(["study", "strategy", "reason"]).size().rename("days").reset_index()
            )
            if len(skipped)
            else "None."
        ),
        "",
    ]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="powertrade-backtest", description=__doc__)
    parser.add_argument("--config", default=None)
    parser.add_argument("--trading-config", default=None)
    parser.add_argument("--backtest-config", default=None)
    parser.add_argument("--only", nargs="+", default=None, help="strategy families to run")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    tcfg = load_trading_config(args.trading_config)
    bcfg = load_backtest_config(args.backtest_config)
    tz = cfg.market.timezone
    hourly = load_market_data(cfg, "hour", with_regime=False)
    qh = load_market_data(cfg, "quarterhour", with_regime=False)
    preds = pd.read_parquet(resolve_path(tcfg.forecasts.predictions))
    models = [m for m in tcfg.forecasts.models if m in preds]
    qh_forecasts = quarter_hour_forecasts(tcfg)
    market = build_market(cfg, hourly, qh, preds, qh_forecasts)
    jobs = build_jobs(cfg, tcfg, bcfg, qh, models, list(qh_forecasts))
    if args.only:
        jobs = [j for j in jobs if j.family in args.only]

    out = resolve_path(cfg.storage.reports_dir) / "backtest"
    out.mkdir(parents=True, exist_ok=True)
    daily_frames, metric_rows, year_frames, exposure_frames, worst, skips = [], [], [], [], [], []
    for job in jobs:
        res: BacktestResult = run_backtest(job.strategy, market, job.days)
        logger.info(
            "%-32s %-12s %4d days, %3d skipped",
            res.strategy,
            job.study,
            len(res.daily),
            len(res.skipped),
        )
        label = job.label or ("perfect_foresight" if res.perfect_foresight else "tradeable")
        for day, reason in res.skipped.items():
            skips.append(
                {"study": job.study, "strategy": res.strategy, "day": day, "reason": reason}
            )
        if res.daily.empty:
            continue
        pnl = res.daily["pnl_eur"]
        pnl.index = pd.Index(res.daily.index, name="day")
        meta = {"study": job.study, "family": job.family, "strategy": res.strategy, "label": label}
        metric_rows.append(
            {
                **meta,
                **risk_metrics(
                    pnl,
                    job.capital_eur,
                    capacity_mw=job.capacity_mw,
                    annual_capital_charge_eur=job.annual_capital_charge_eur,
                ),
            }
        )
        years = pd.Series([d.year for d in pnl.index], index=pnl.index)
        yearly = by_period(pnl, years, job.capital_eur).reset_index()
        for k, v in meta.items():
            yearly.insert(0, k, v)
        year_frames.append(yearly)
        d = res.daily.reset_index().assign(**meta)
        daily_frames.append(d)
        prof = exposure_profile(res.exposure, tz).reset_index()
        if len(prof):
            exposure_frames.append(prof.assign(**meta))
        w = pnl.nsmallest(bcfg.report.worst_days).rename("pnl_eur").reset_index()
        worst.append(w.assign(**meta))

    metrics = pd.DataFrame(metric_rows)
    skipped = pd.DataFrame(skips, columns=["study", "strategy", "day", "reason"])
    metrics.to_csv(out / "metrics.csv", index=False)
    skipped.to_csv(out / "skipped_days.csv", index=False)
    if year_frames:
        pd.concat(year_frames).to_csv(out / "metrics_by_year.csv", index=False)
    common = None
    if daily_frames:
        daily = pd.concat(daily_frames, ignore_index=True)
        daily["day"] = pd.to_datetime(daily["day"])
        daily.to_parquet(out / "daily_pnl.parquet", index=False)
        common = common_day_comparison(daily)
        test_start = bcfg.periods.quarter_hour_test_start
        if test_start is not None:
            qh_test = common_day_comparison(
                daily[daily["study"] == "quarter_hour"], test_start, "_test"
            )
            common = pd.concat([common, qh_test], ignore_index=True)
        common.to_csv(out / "common_days.csv", index=False)
    if exposure_frames:
        pd.concat(exposure_frames).to_csv(out / "exposure_profile.csv", index=False)
    if worst:
        pd.concat(worst).to_csv(out / "worst_days.csv", index=False)
    capex = (
        bcfg.battery_capex_eur_per_kwh * tcfg.battery.energy_mwh * 1000
        if bcfg.battery_capex_eur_per_kwh
        else None
    )
    coverage = capital_coverage_grid(metrics, capex, bcfg.capital_charge)
    if len(coverage):
        coverage.to_csv(out / "capital_coverage.csv", index=False)
    write_report(out, metrics, tcfg, bcfg, skipped, common, coverage)

    show = [
        "study",
        "strategy",
        "days",
        "total_pnl_eur",
        "pnl_ex_worst5_eur",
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
    with pd.option_context(
        "display.width", 250, "display.max_columns", 30, "display.max_rows", 200
    ):
        print(metrics[[c for c in show if c in metrics]].round(2).to_string(index=False))
        if common is not None and len(common):
            print("\nSame-day comparison")
            print(common.round(4).to_string(index=False))
        if len(coverage):
            print("\nCapital-charge coverage")
            print(coverage.round(3).to_string(index=False))
        if len(skipped):
            print("\nSkipped days")
            print(skipped.groupby(["study", "strategy", "reason"]).size().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
