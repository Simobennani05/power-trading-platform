"""Reproducible forecasting experiment: build features, walk forward, evaluate, save.

Run::

    python -m powertrade.forecasting.experiment                  # all tasks, all models
    python -m powertrade.forecasting.experiment --tasks day_ahead --models naive lightgbm

Outputs (per task) under ``reports/forecasting/<task>/``:

* ``predictions.parquet``: actual price, reference, and one column per model,
  labelled ``validation`` or ``test``; forecasts are out-of-sample only
* ``metrics.csv``, ``monthly_mae.csv``, ``dm_test.csv`` (test period)
* ``feature_importance.csv`` (native importances and LightGBM permutation importance)
* ``run.json``: config, fingerprint, git commit, library versions, notes

Final models (trained on every row up to the end of the study) are saved to
``data/models/<task>/``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from powertrade.config.loader import PROJECT_ROOT, config_fingerprint, load_config, resolve_path
from powertrade.config.models import PlatformConfig
from powertrade.data.data_loader import load_market_data
from powertrade.data.preprocessing import HOURLY_MTU
from powertrade.data.timeutils import delivery_day_bounds_utc
from powertrade.features.feature_engineering import (
    FeatureTable,
    build_day_ahead_table,
    build_hours_ahead_table,
)
from powertrade.forecasting.benchmarks import Forecaster, build_benchmark
from powertrade.forecasting.evaluation import dm_table, metrics_table, monthly_mae
from powertrade.forecasting.ml_models import build_ml_model
from powertrade.forecasting.registry import environment_info, save_model
from powertrade.forecasting.walk_forward import (
    monthly_folds,
    permutation_importance,
    walk_forward,
)

logger = logging.getLogger("powertrade.forecasting")

DEFAULT_FORECAST_CONFIG = PROJECT_ROOT / "config" / "forecasting.yaml"
BENCHMARKS = ("naive", "seasonal_naive", "linear", "expert_arx")
ML_MODELS = ("random_forest", "lightgbm", "xgboost")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Periods(_Strict):
    train_start: dt.date
    validation_start: dt.date
    test_start: dt.date
    end: dt.date


class TaskConfig(_Strict):
    description: str
    kind: Literal["day_ahead", "hours_ahead"]
    include_res_forecasts: bool = False
    horizon_hours: int = Field(default=24, ge=1)


class PermutationConfig(_Strict):
    n_repeats: int = Field(ge=1)
    max_rows: int = Field(ge=100)


class EvaluationConfig(_Strict):
    mape_min_abs_price: float = Field(gt=0)
    permutation_importance: PermutationConfig


class ForecastConfig(_Strict):
    seed: int
    periods: Periods
    refit: Literal["monthly"]
    tasks: dict[str, TaskConfig]
    models: dict[str, dict[str, Any]]
    evaluation: EvaluationConfig


def load_forecast_config(path: str | Path | None = None) -> ForecastConfig:
    with Path(path or DEFAULT_FORECAST_CONFIG).open(encoding="utf-8") as fh:
        return ForecastConfig.model_validate(yaml.safe_load(fh))


def make_factory(name: str, fcfg: ForecastConfig, task: TaskConfig) -> Any:
    params = fcfg.models.get(name, {})
    if name in BENCHMARKS:
        return lambda: build_benchmark(name, params, task.kind, task.horizon_hours)
    if name in ML_MODELS:
        return lambda: build_ml_model(name, params, fcfg.seed)
    raise KeyError(f"unknown model {name!r}")


def build_table(
    name: str, task: TaskConfig, hourly: pd.DataFrame, cfg: PlatformConfig
) -> FeatureTable:
    if task.kind == "day_ahead":
        return build_day_ahead_table(
            hourly, cfg, include_res_forecasts=task.include_res_forecasts, task=name
        )
    return build_hours_ahead_table(hourly, cfg, task.horizon_hours, task=name)


def study_window(hourly: pd.DataFrame, fcfg: ForecastConfig, cfg: PlatformConfig) -> pd.DataFrame:
    """Restrict to the study period and the hourly day-ahead MTU regime."""
    start, end = delivery_day_bounds_utc(
        fcfg.periods.train_start, fcfg.periods.end, cfg.market.timezone
    )
    out = hourly[(hourly.index >= start) & (hourly.index < end)]
    if "da_mtu_regime" in out:
        out = out[out["da_mtu_regime"] == HOURLY_MTU].drop(columns="da_mtu_regime")
    return out


def run_task(
    name: str,
    task: TaskConfig,
    hourly: pd.DataFrame,
    cfg: PlatformConfig,
    fcfg: ForecastConfig,
    models: Sequence[str],
    out_dir: Path,
    model_dir: Path | None,
) -> pd.DataFrame:
    """Walk forward every model on one task; write reports; return metrics."""
    tz = cfg.market.timezone
    table = build_table(name, task, hourly, cfg)
    val_start, _ = delivery_day_bounds_utc(
        fcfg.periods.validation_start, fcfg.periods.test_start, tz
    )
    test_start, end = delivery_day_bounds_utc(fcfg.periods.test_start, fcfg.periods.end, tz)
    folds = monthly_folds(val_start, end, tz)
    logger.info(
        "[%s] %d rows, %d features, %d monthly folds",
        name,
        len(table.X),
        table.X.shape[1],
        len(folds),
    )

    target_idx = pd.DatetimeIndex(table.y.index)
    preds = pd.DataFrame(
        {"actual": table.y, "reference": table.reference, "origin_utc": table.origin}
    )
    preds["period"] = np.where(target_idx >= test_start, "test", "validation")
    last_models: dict[str, Forecaster] = {}
    timing: dict[str, float] = {}
    for model_name in models:
        result = walk_forward(table, make_factory(model_name, fcfg, task), folds, cfg)
        preds[model_name] = result.predictions
        timing[model_name] = round(result.fit_seconds, 1)
        if result.last_model is not None:
            last_models[model_name] = result.last_model
        logger.info(
            "[%s] %-15s %d folds, fit %.1fs", name, model_name, result.n_folds, result.fit_seconds
        )

    preds = preds[target_idx >= val_start].dropna(subset=list(models))
    out_dir.mkdir(parents=True, exist_ok=True)
    preds.to_parquet(out_dir / "predictions.parquet")
    metrics = metrics_table(preds, list(models), mape_min_abs=fcfg.evaluation.mape_min_abs_price)
    metrics.insert(0, "task", name)
    metrics.to_csv(out_dir / "metrics.csv", index=False)
    monthly_mae(preds, list(models), tz).to_csv(out_dir / "monthly_mae.csv")
    test_preds = preds[preds["period"] == "test"]
    dm_table(test_preds, list(models), tz).to_csv(out_dir / "dm_test.csv", index=False)

    importance = []
    for model_name, model in last_models.items():
        native = model.feature_importance()
        if native is not None:
            total = native.sum()
            for feat, val in native.items():
                importance.append(
                    {
                        "model": model_name,
                        "kind": "native",
                        "feature": feat,
                        "value": float(val / total) if total else float(val),
                    }
                )
    if "lightgbm" in last_models and len(test_preds):
        pcfg = fcfg.evaluation.permutation_importance
        sample = test_preds.index[-pcfg.max_rows :]
        perm = permutation_importance(
            last_models["lightgbm"],
            table.X.loc[sample],
            table.y.loc[sample],
            pcfg.n_repeats,
            fcfg.seed,
        )
        for _, row in perm.iterrows():
            importance.append(
                {
                    "model": "lightgbm",
                    "kind": "permutation_mae_increase",
                    "feature": row["feature"],
                    "value": row["mae_increase"],
                }
            )
    pd.DataFrame(importance).to_csv(out_dir / "feature_importance.csv", index=False)

    run_meta = {
        "task": name,
        "description": task.description,
        "notes": table.notes,
        "assumed_available_features": sorted(table.assumed_available),
        "features": list(table.X.columns),
        "n_rows_total": len(table.X),
        "n_predictions": {p: int((preds["period"] == p).sum()) for p in ("validation", "test")},
        "fit_seconds": timing,
        "platform_config_fingerprint": config_fingerprint(cfg),
        "forecast_config": fcfg.model_dump(mode="json"),
        "created_utc": dt.datetime.now(dt.UTC).isoformat(),
        **environment_info(),
    }
    (out_dir / "run.json").write_text(json.dumps(run_meta, indent=2, default=str), encoding="utf-8")

    if model_dir is not None:
        for model_name in models:
            factory = make_factory(model_name, fcfg, task)
            final = factory().fit(table.X, table.y)
            save_model(
                final,
                model_dir / name,
                model_name,
                {
                    "task": name,
                    "model": model_name,
                    "features": list(table.X.columns),
                    "trained_through_utc": str(target_idx.max()),
                    "params": fcfg.models.get(model_name, {}),
                },
            )
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="powertrade-forecast", description="Walk-forward price forecasting experiment."
    )
    parser.add_argument("--config", default=None, help="platform config YAML")
    parser.add_argument("--forecast-config", default=None, help="forecasting config YAML")
    parser.add_argument("--tasks", nargs="+", default=None)
    parser.add_argument("--models", nargs="+", default=None)
    parser.add_argument("--no-save-models", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    fcfg = load_forecast_config(args.forecast_config)
    np.random.seed(fcfg.seed)
    tasks = args.tasks or list(fcfg.tasks)
    models = args.models or list(fcfg.models)
    hourly = study_window(load_market_data(cfg, "hour"), fcfg, cfg)
    report_root = resolve_path(cfg.storage.reports_dir) / "forecasting"
    model_root = (
        None if args.no_save_models else resolve_path(cfg.storage.processed_dir).parent / "models"
    )
    all_metrics = []
    for name in tasks:
        all_metrics.append(
            run_task(
                name, fcfg.tasks[name], hourly, cfg, fcfg, models, report_root / name, model_root
            )
        )
    summary = pd.concat(all_metrics, ignore_index=True)
    summary.to_csv(report_root / "metrics_summary.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        cols = [
            "task",
            "period",
            "model",
            "mae",
            "rmse",
            "smape_pct",
            "mape_pct",
            "directional_accuracy",
            "rmae_vs_seasonal_naive",
        ]
        print(summary[cols].round(3).to_string(index=False))
        for name in tasks:
            dm_path = report_root / name / "dm_test.csv"
            if dm_path.exists():
                print(f"\nDiebold-Mariano, test period, {name}")
                print(pd.read_csv(dm_path).round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
