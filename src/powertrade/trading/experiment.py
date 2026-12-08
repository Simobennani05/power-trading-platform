"""Phase 4 study: fundamentals, Strategies A and B, and battery dispatch.

Run ``python -m powertrade.trading.experiment`` after the data pipeline and the
day-ahead forecasting task. Outputs go to ``reports/trading/``:

* ``fundamentals/``: price statistics, driver correlations, merit-order slope,
  hourly profile, 15-minute shape
* ``strategy_a/``: daily P&L per forecast model, summary
* ``strategy_b/``: spread statistics, daily P&L per signal model, summary
* ``battery/``: daily results per dispatch mode, schedules, summary
* ``run.json``: configuration and assumptions used

Labels: ``perfect_foresight`` rows use realised prices to decide and are
non-tradable upper bounds. Every other row decides with information public at
D-1 12:00 and is settled at realised prices.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict

from powertrade.analysis import fundamentals
from powertrade.config import PlatformConfig, load_config, resolve_path
from powertrade.config.loader import PROJECT_ROOT
from powertrade.data.data_loader import load_market_data
from powertrade.data.timeutils import (
    delivery_day_bounds_utc,
    last_complete_day,
    previous_day_same_time,
)
from powertrade.optimization.battery import BatteryParams
from powertrade.optimization.dispatch import run_dispatch
from powertrade.trading import strategy_a, strategy_b
from powertrade.trading.costs import CostModel
from powertrade.trading.strategy_a import ShapeTradeParams, day_list
from powertrade.trading.strategy_b import SpreadTradeParams

logger = logging.getLogger("powertrade.trading")

DEFAULT_TRADING_CONFIG = PROJECT_ROOT / "config" / "trading.yaml"
PF = "perfect_foresight"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TradingPeriods(_Strict):
    test_start: dt.date
    test_end: dt.date
    quarter_hour_start: dt.date
    quarter_hour_end: dt.date | None = None


class ForecastInputs(_Strict):
    predictions: str
    models: list[str]
    primary: str
    # 15-minute forecasts (powertrade-forecast-qh), used in the 15-minute study.
    quarter_hour_predictions: str | None = None
    quarter_hour_models: list[str] = []
    quarter_hour_primary: str | None = None


class StrategyAConfig(_Strict):
    k: int
    threshold_eur_mwh: float
    position_mw: float


class StrategyBConfig(_Strict):
    threshold_eur_mwh: float
    position_mw: float
    ridge_alpha: float
    min_train_days: int


class BatteryConfig(_Strict):
    power_mw: float
    energy_mwh: float
    eta_charge: float
    eta_discharge: float
    soc_min: float
    soc_max: float
    soc_target: float
    max_cycles_per_day: float | None
    degradation_eur_per_mwh: float


class TradingConfig(_Strict):
    periods: TradingPeriods
    forecasts: ForecastInputs
    costs: CostModel
    strategy_a: StrategyAConfig
    strategy_b: StrategyBConfig
    battery: BatteryConfig


def battery_params(tcfg: TradingConfig) -> BatteryParams:
    """Battery parameters, paying the same per-leg day-ahead cost as the strategies."""
    return BatteryParams(**tcfg.battery.model_dump(), trading_fee_eur_per_mwh=tcfg.costs.per_leg)


def load_trading_config(path: str | Path | None = None) -> TradingConfig:
    with open(path or DEFAULT_TRADING_CONFIG, encoding="utf-8") as fh:
        return TradingConfig.model_validate(yaml.safe_load(fh))


def quarter_hour_forecasts(tcfg: TradingConfig) -> dict[str, pd.Series]:
    """15-minute model forecasts named ``qh_<model>``; empty if not configured or not run."""
    f = tcfg.forecasts
    if not f.quarter_hour_predictions:
        return {}
    path = resolve_path(f.quarter_hour_predictions)
    if not path.exists():
        logger.warning("15-minute forecasts not found at %s; run powertrade-forecast-qh", path)
        return {}
    preds = pd.read_parquet(path)
    names = list(
        dict.fromkeys(
            [*([f.quarter_hour_primary] if f.quarter_hour_primary else []), *f.quarter_hour_models]
        )
    )
    return {f"qh_{m}": preds[m].dropna() for m in names if m in preds}


def _window(frame: pd.DataFrame | pd.Series, start: dt.date, end: dt.date, tz: str) -> Any:
    lo, hi = delivery_day_bounds_utc(start, end, tz)
    idx = pd.DatetimeIndex(frame.index)
    return frame[(idx >= lo) & (idx < hi)]


def _complete_days(series: pd.Series, tz: str) -> list[dt.date]:
    """Local days on which ``series`` has a value for every interval."""
    s = series.dropna()
    idx = pd.DatetimeIndex(s.index)
    if len(idx) < 2:
        return []
    step = pd.Series(idx[1:] - idx[:-1]).min()
    counts = s.groupby(idx.tz_convert(tz).date).size()
    out: list[dt.date] = []
    for day_key, n in counts.items():
        day = cast(dt.date, day_key)
        start = pd.Timestamp(day).tz_localize(tz)
        end = pd.Timestamp(day + dt.timedelta(days=1)).tz_localize(tz)
        if n == (end - start) // step:
            out.append(day)
    return out


def previous_day_forecast(price: pd.Series, tz: str) -> pd.Series:
    """Naive forecast: same local time on D-1 (public at D-2 13:00, before D-1 12:00)."""
    # Wall-clock shift: on the repeated autumn hour the first occurrence is
    # used; the spring gap takes the next hour of the previous day.
    out = previous_day_same_time(price, pd.DatetimeIndex(price.index), tz)
    return out.rename("naive_d1")


def run_fundamentals(
    hourly: pd.DataFrame, qh: pd.DataFrame, tcfg: TradingConfig, tz: str, out: Path
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    hourly_regime = _window(hourly, dt.date(2018, 10, 1), tcfg.periods.quarter_hour_start, tz)
    fundamentals.price_statistics(hourly_regime["price_da"], tz).to_csv(
        out / "price_statistics.csv"
    )
    fundamentals.driver_correlations(hourly_regime, tz=tz).to_csv(out / "driver_correlations.csv")
    if "residual_load" in hourly_regime:
        fundamentals.merit_order_slope(hourly_regime, tz=tz).to_csv(out / "merit_order_slope.csv")
    fundamentals.hourly_profile(hourly_regime["price_da"], tz).to_csv(out / "hourly_profile.csv")
    qh_regime = _window(qh["price_da"], tcfg.periods.quarter_hour_start, dt.date(2100, 1, 1), tz)
    if len(qh_regime):
        fundamentals.quarter_hour_shape(qh_regime.dropna(), tz).to_csv(
            out / "quarter_hour_shape.csv"
        )


def run_strategy_a(
    hourly: pd.DataFrame, preds: pd.DataFrame, tcfg: TradingConfig, tz: str, out: Path
) -> pd.DataFrame:
    out.mkdir(parents=True, exist_ok=True)
    p = tcfg.periods
    actual = _window(hourly["price_da"], p.test_start, p.test_end, tz)
    params = ShapeTradeParams(**tcfg.strategy_a.model_dump())
    signals = {m: preds[m] for m in tcfg.forecasts.models if m in preds}
    signals[PF] = actual
    rows = []
    for name, fc in signals.items():
        daily, _positions = strategy_a.shape_trade(
            _window(fc, p.test_start, p.test_end, tz), actual, params, tcfg.costs, tz
        )
        daily.to_csv(out / f"daily_{name}.csv")
        rows.append({"signal": name, **strategy_a.summarise(daily)})
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    return summary


def run_strategy_b(
    qh: pd.DataFrame, cfg: PlatformConfig, tcfg: TradingConfig, tz: str, out: Path
) -> pd.DataFrame | None:
    if "id_aep" not in qh or qh["id_aep"].notna().sum() == 0:
        logger.warning("no ID-AEP data: Strategy B skipped")
        return None
    out.mkdir(parents=True, exist_ok=True)
    spread = strategy_b.spread_series(qh["price_da"], qh["id_aep"])
    strategy_b.spread_statistics(spread, tz).to_csv(out / "spread_statistics.csv")
    first_spread_day = pd.DatetimeIndex(spread.index).tz_convert(tz).date.min()
    start = max(tcfg.periods.test_start, first_spread_day)
    # Same rule as the backtest: trade only local days on which both the
    # day-ahead price and ID-AEP are complete (a partly published last day is out).
    end_day = min(
        last_complete_day(qh["price_da"], 15, tz), last_complete_day(qh["id_aep"], 15, tz)
    )
    complete = set(_complete_days(spread, tz))
    test_days = [d for d in day_list(start, end_day + dt.timedelta(days=1)) if d in complete]
    window = pd.DatetimeIndex(_window(qh, start, end_day + dt.timedelta(days=1), tz).index)
    window_days = np.asarray(window.tz_convert(tz).date)
    target_index = window[np.isin(window_days, list(complete))]
    feats = strategy_b.spread_features(spread, pd.DatetimeIndex(qh.index), tz)
    extra = qh[["load_forecast"]] if "load_forecast" in qh else None
    s = tcfg.strategy_b
    signals = {
        "seasonal_mean": strategy_b.expected_spread_mean(feats).reindex(target_index),
        "ridge": strategy_b.expected_spread_ridge(
            feats, spread, test_days, s.ridge_alpha, s.min_train_days, extra, tz
        ).reindex(target_index),
        PF: spread.reindex(target_index),
    }
    params = SpreadTradeParams(threshold_eur_mwh=s.threshold_eur_mwh, position_mw=s.position_mw)
    rows = []
    for name, expected in signals.items():
        trades = strategy_b.spread_trade(
            expected,
            qh["price_da"],
            qh["id_aep"],
            params,
            tcfg.costs,
            cfg.market.quarter_hour_mtu_start,
            tz,
        )
        daily = strategy_b.daily_pnl(trades, tz)
        daily.to_csv(out / f"daily_{name}.csv")
        regime = pd.Series(
            [
                "quarter_hour_mtu" if d >= cfg.market.quarter_hour_mtu_start else "hourly_mtu"
                for d in daily.index
            ],
            index=daily.index,
        )
        for reg, grp in daily.groupby(regime):
            traded = grp[grp["traded"]]
            rows.append(
                {
                    "signal": name,
                    "regime": reg,
                    "days": len(grp),
                    "days_traded": len(traded),
                    "total_pnl_eur": grp["pnl_eur"].sum(),
                    "mean_daily_pnl_eur": grp["pnl_eur"].mean(),
                    "hit_rate_traded_days": (traded["pnl_eur"] > 0).mean()
                    if len(traded)
                    else float("nan"),
                    "volume_mwh": grp["volume_mwh"].sum(),
                    "pnl_per_mwh_eur": grp["pnl_eur"].sum() / grp["volume_mwh"].sum()
                    if grp["volume_mwh"].sum() > 0
                    else float("nan"),
                }
            )
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    return summary


def _battery_summary(study: str, forecast: str, res: Any) -> dict[str, Any]:
    d = res.daily
    return {
        "study": study,
        "mode": res.mode,
        "forecast": forecast,
        "days": len(d),
        "days_skipped": len(res.skipped_days),
        "total_pnl_eur": d["pnl_eur"].sum() if len(d) else float("nan"),
        "mean_daily_pnl_eur": d["pnl_eur"].mean() if len(d) else float("nan"),
        "cycles_per_day": d["cycles"].mean() if len(d) else float("nan"),
        "end_energy_mwh": d["energy_end_mwh"].iloc[-1] if len(d) else float("nan"),
    }


def run_battery(
    hourly: pd.DataFrame,
    qh: pd.DataFrame,
    preds: pd.DataFrame,
    tcfg: TradingConfig,
    tz: str,
    out: Path,
) -> pd.DataFrame:
    out.mkdir(parents=True, exist_ok=True)
    params = battery_params(tcfg)
    p = tcfg.periods
    rows = []

    actual_h = _window(hourly["price_da"], p.test_start, p.test_end, tz)
    days_h = _complete_days(actual_h, tz)
    primary = tcfg.forecasts.primary
    runs: list[tuple[str, str, pd.Series | None]] = [(PF, "actual", None)]
    for mode in ("forecast_daily", "rolling_horizon", "greedy"):
        runs.append((mode, primary, preds[primary]))
    for model in tcfg.forecasts.models:
        if model != primary and model in preds:
            runs.append(("forecast_daily", model, preds[model]))
    for mode, fc_name, fc in runs:
        res = run_dispatch(mode, actual_h, fc, params, days_h, tz)
        res.daily.to_csv(out / f"daily_hourly_{mode}_{fc_name}.csv")
        rows.append(_battery_summary("hourly_mtu_test", fc_name, res))
        logger.info("battery hourly %s/%s done", mode, fc_name)

    qh_end = p.quarter_hour_end or dt.date(2100, 1, 1)
    actual_q = _window(qh["price_da"], p.quarter_hour_start, qh_end, tz).dropna()
    if len(actual_q):
        days_q = _complete_days(actual_q, tz)
        naive = previous_day_forecast(
            _window(qh["price_da"], p.quarter_hour_start - dt.timedelta(days=1), qh_end, tz), tz
        )
        runs_q: list[tuple[str, str, pd.Series | None]] = [
            (PF, "actual", None),
            ("forecast_daily", "naive_d1", naive),
            ("rolling_horizon", "naive_d1", naive),
            ("greedy", "naive_d1", naive),
        ]
        qh_fc = quarter_hour_forecasts(tcfg)
        primary_q = f"qh_{tcfg.forecasts.quarter_hour_primary}"
        for name, series in qh_fc.items():
            modes = (
                ("forecast_daily", "rolling_horizon", "greedy")
                if name == primary_q
                else ("forecast_daily",)
            )
            runs_q += [(mode, name, series) for mode in modes]
        for mode, fc_name, fc in runs_q:
            res = run_dispatch(mode, actual_q, fc, params, days_q, tz)
            res.daily.to_csv(out / f"daily_quarterhour_{mode}_{fc_name}.csv")
            rows.append(_battery_summary("quarter_hour_mtu", fc_name, res))
            logger.info("battery quarter-hour %s/%s done", mode, fc_name)

    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="powertrade-trading", description="Strategies A and B and battery dispatch."
    )
    parser.add_argument("--config", default=None)
    parser.add_argument("--trading-config", default=None)
    parser.add_argument(
        "--parts", nargs="+", default=["fundamentals", "strategy_a", "strategy_b", "battery"]
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    tcfg = load_trading_config(args.trading_config)
    tz = cfg.market.timezone
    hourly = load_market_data(cfg, "hour", with_regime=False)
    qh = load_market_data(cfg, "quarterhour", with_regime=False)
    out_root = resolve_path(cfg.storage.reports_dir) / "trading"
    preds = pd.DataFrame()
    if {"strategy_a", "battery"} & set(args.parts):
        preds = pd.read_parquet(resolve_path(tcfg.forecasts.predictions))

    printed: dict[str, pd.DataFrame] = {}
    if "fundamentals" in args.parts:
        run_fundamentals(hourly, qh, tcfg, tz, out_root / "fundamentals")
    if "strategy_a" in args.parts:
        printed["Strategy A (test period)"] = run_strategy_a(
            hourly, preds, tcfg, tz, out_root / "strategy_a"
        )
    if "strategy_b" in args.parts:
        b = run_strategy_b(qh, cfg, tcfg, tz, out_root / "strategy_b")
        if b is not None:
            printed["Strategy B"] = b
    if "battery" in args.parts:
        printed["Battery"] = run_battery(hourly, qh, preds, tcfg, tz, out_root / "battery")

    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "run.json").write_text(
        json.dumps({"trading_config": tcfg.model_dump(mode="json"), "parts": args.parts}, indent=2)
    )
    with pd.option_context("display.width", 220, "display.max_columns", 20):
        for title, table in printed.items():
            print(f"\n{title}")
            print(table.round(3).to_string(index=False))
        fund = out_root / "fundamentals"
        for name in ("price_statistics", "driver_correlations", "merit_order_slope"):
            path = fund / f"{name}.csv"
            if path.exists():
                print(f"\n{name}")
                print(pd.read_csv(path).round(3).to_string(index=False))
        spread_stats = out_root / "strategy_b" / "spread_statistics.csv"
        if spread_stats.exists():
            print("\nID-AEP minus DA spread (EUR/MWh)")
            print(pd.read_csv(spread_stats).round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
