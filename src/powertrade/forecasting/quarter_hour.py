"""15-minute day-ahead price forecast: hourly level plus intra-hour shape.

Run::

    powertrade-forecast-qh            # or python -m powertrade.forecasting.quarter_hour

For every quarter-hour ``q`` of delivery day D, at D-1 12:00::

    forecast(q) = level(hour of q) + shape(q)

* ``level``: the hourly day-ahead model (XGBoost by default), trained on the
  hourly history (from 2019; after 2025-09-30 the hourly value is the mean of
  the four quarter-hour prices) with the Phase 3 features.
* ``shape``: the quarter-hour's deviation from its hourly mean, from a model
  trained on the 15-minute regime only (:mod:`powertrade.features.quarter_hour`).

Both are refitted monthly (walk-forward) on targets published before the
month's first forecast origin. Models compared (all out of sample):

========================  ==================================================
``naive``                 price of the same quarter-hour on D-1
``seasonal_naive``        price of the same quarter-hour on D-7
``level_flat``            hourly level, the same for all four quarters
``level_naive_shape``     level + D-1 deviation of the same quarter-hour
``level_mean_shape``      level + mean D-1..D-7 deviation of the quarter-hour
``level_ml_shape``        level + shape model
========================  ==================================================

Outputs in ``reports/forecasting/day_ahead_qh/``: ``predictions.parquet``,
``metrics.csv``, ``shape_metrics.csv``, ``monthly_mae.csv``, ``dm_test.csv``,
``feature_importance.csv`` and ``run.json``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from powertrade.config.loader import PROJECT_ROOT, config_fingerprint, load_config, resolve_path
from powertrade.config.models import PlatformConfig
from powertrade.data.data_loader import load_market_data
from powertrade.data.timeutils import delivery_day_bounds_utc
from powertrade.features.feature_engineering import PRICE, build_day_ahead_table
from powertrade.features.quarter_hour import (
    _lookup,
    _slot_matrix,
    build_shape_table,
    local_slots,
)
from powertrade.forecasting.evaluation import dm_table, metrics_table, monthly_mae, point_metrics
from powertrade.forecasting.ml_models import build_ml_model
from powertrade.forecasting.registry import environment_info
from powertrade.forecasting.walk_forward import monthly_folds, walk_forward

logger = logging.getLogger("powertrade.forecasting.qh")

DEFAULT_QH_CONFIG = PROJECT_ROOT / "config" / "forecasting_qh.yaml"
TASK = "day_ahead_qh"
MODELS = (
    "naive",
    "seasonal_naive",
    "level_flat",
    "level_naive_shape",
    "level_mean_shape",
    "level_ml_shape",
)
PRIMARY = "level_ml_shape"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QHPeriods(_Strict):
    level_train_start: dt.date
    regime_start: dt.date
    validation_start: dt.date
    test_start: dt.date
    end: dt.date | None = None


class ModelSpec(_Strict):
    name: str
    params: dict[str, Any] = Field(default_factory=dict)


class QHEvaluation(_Strict):
    mape_min_abs_price: float = Field(gt=0)


class QHForecastConfig(_Strict):
    seed: int
    periods: QHPeriods
    min_shape_train_days: int = Field(ge=7)
    level_model: ModelSpec
    shape_model: ModelSpec
    evaluation: QHEvaluation


def load_qh_config(path: str | Path | None = None) -> QHForecastConfig:
    with Path(path or DEFAULT_QH_CONFIG).open(encoding="utf-8") as fh:
        return QHForecastConfig.model_validate(yaml.safe_load(fh))


def last_complete_day(series: pd.Series, tz: str) -> dt.date:
    """Last local day whose every quarter-hour has a value."""
    s = series.dropna()
    days, _, _ = local_slots(pd.DatetimeIndex(s.index), tz)
    counts = pd.Series(1, index=days).groupby(level=0).size()
    for day in sorted(counts.index, reverse=True):
        start = pd.Timestamp(day).tz_localize(tz)
        end = pd.Timestamp(day + dt.timedelta(days=1)).tz_localize(tz)
        if counts[day] == int((end - start).total_seconds() // 900):
            return day  # type: ignore[no-any-return]
    raise ValueError("no complete day")


def naive_forecasts(price: pd.Series, tz: str) -> pd.DataFrame:
    """Same quarter-hour on D-1 and D-7 (both public at D-1 12:00)."""
    idx = pd.DatetimeIndex(price.index)
    days, slots, _ = local_slots(idx, tz)
    mat = _slot_matrix(price, days, slots)
    out = {}
    for name, k in (("naive", 1), ("seasonal_naive", 7)):
        src = pd.Index([d - dt.timedelta(days=k) for d in days])
        out[name] = _lookup(mat, src, slots)
    return pd.DataFrame(out, index=idx)


def run(
    hourly: pd.DataFrame,
    qh: pd.DataFrame,
    cfg: PlatformConfig,
    qcfg: QHForecastConfig,
    out_dir: Path,
) -> pd.DataFrame:
    """Walk forward level and shape models; write reports; return the metrics table."""
    tz = cfg.market.timezone
    p = qcfg.periods
    end_day = p.end or last_complete_day(qh[PRICE], tz) + dt.timedelta(days=1)
    val_start, end = delivery_day_bounds_utc(p.validation_start, end_day, tz)
    test_start, _ = delivery_day_bounds_utc(p.test_start, end_day, tz)
    folds = monthly_folds(val_start, end, tz)

    # Hourly level: Phase 3 features on the hourly history (both regimes).
    lvl_start, _ = delivery_day_bounds_utc(p.level_train_start, end_day, tz)
    h = hourly[(hourly.index >= lvl_start) & (hourly.index < end)]
    level_table = build_day_ahead_table(h, cfg, task=f"{TASK}_level")
    spec = qcfg.level_model
    level = walk_forward(
        level_table, lambda: build_ml_model(spec.name, dict(spec.params), qcfg.seed), folds, cfg
    )
    logger.info("level %s: %d folds, fit %.1fs", spec.name, level.n_folds, level.fit_seconds)

    # Intra-hour shape: 15-minute regime only.
    q = qh[(qh.index >= lvl_start) & (qh.index < end)]
    shape_table = build_shape_table(q, cfg, regime_start=p.regime_start, task=f"{TASK}_shape")
    sspec = qcfg.shape_model
    shape = walk_forward(
        shape_table,
        lambda: build_ml_model(sspec.name, dict(sspec.params), qcfg.seed),
        folds,
        cfg,
        min_train_rows=96 * qcfg.min_shape_train_days,
    )
    logger.info("shape %s: %d folds, fit %.1fs", sspec.name, shape.n_folds, shape.fit_seconds)

    idx = pd.DatetimeIndex(shape_table.y.index)
    level_q = level.predictions.reindex(idx.floor("h")).to_numpy()
    actual = q[PRICE].reindex(idx)
    naive = naive_forecasts(q[PRICE], tz).reindex(idx)
    sx = shape_table.X
    preds = pd.DataFrame(
        {
            "actual": actual.to_numpy(),
            "reference": naive["naive"].to_numpy(),
            "origin_utc": shape_table.origin.to_numpy(),
            "naive": naive["naive"].to_numpy(),
            "seasonal_naive": naive["seasonal_naive"].to_numpy(),
            "level_flat": level_q,
            "level_naive_shape": level_q + sx["dev_d1_same_slot"].to_numpy(),
            "level_mean_shape": level_q + sx["dev_7d_mean_same_slot"].to_numpy(),
            "level_ml_shape": level_q + shape.predictions.to_numpy(),
            # Components, for the shape evaluation and the dashboard.
            "level": level_q,
            "shape_actual": shape_table.y.to_numpy(),
            "shape_ml": shape.predictions.to_numpy(),
        },
        index=idx,
    )
    preds.index.name = "timestamp_utc"
    preds["period"] = np.where(idx >= test_start, "test", "validation")
    preds = preds[idx >= val_start].dropna(subset=[*MODELS, "actual"])

    out_dir.mkdir(parents=True, exist_ok=True)
    preds.to_parquet(out_dir / "predictions.parquet")
    models = list(MODELS)
    metrics = metrics_table(preds, models, mape_min_abs=qcfg.evaluation.mape_min_abs_price)
    metrics.insert(0, "task", TASK)
    metrics.to_csv(out_dir / "metrics.csv", index=False)
    monthly_mae(preds, models, tz).to_csv(out_dir / "monthly_mae.csv")
    dm_table(preds[preds["period"] == "test"], models, tz).to_csv(
        out_dir / "dm_test.csv", index=False
    )
    shape_metrics(preds).to_csv(out_dir / "shape_metrics.csv", index=False)

    rows = []
    for kind, model in (("level", level.last_model), ("shape", shape.last_model)):
        imp = model.feature_importance() if model is not None else None
        if imp is not None:
            total = float(imp.sum())
            for feat, val in imp.items():
                rows.append(
                    {
                        "model": f"{kind}_{(spec if kind == 'level' else sspec).name}",
                        "kind": "native",
                        "feature": feat,
                        "value": float(val) / total if total else float(val),
                    }
                )
    pd.DataFrame(rows, columns=["model", "kind", "feature", "value"]).to_csv(
        out_dir / "feature_importance.csv", index=False
    )
    meta = {
        "task": TASK,
        "description": (
            "Next-day 15-minute prices (from 2025-10-01). Origin D-1 12:00 Europe/Berlin. "
            "Forecast = hourly level (hourly day-ahead model) + intra-hour shape "
            "(model trained on the 15-minute regime only). Tradeable."
        ),
        "notes": level_table.notes + shape_table.notes,
        "level_features": list(level_table.X.columns),
        "shape_features": list(shape_table.X.columns),
        "periods": {**p.model_dump(mode="json"), "end_used": str(end_day)},
        "n_predictions": {k: int((preds["period"] == k).sum()) for k in ("validation", "test")},
        "folds": {"level": level.n_folds, "shape": shape.n_folds},
        "fit_seconds": {"level": round(level.fit_seconds, 1), "shape": round(shape.fit_seconds, 1)},
        "platform_config_fingerprint": config_fingerprint(cfg),
        "forecast_config": qcfg.model_dump(mode="json"),
        "created_utc": dt.datetime.now(dt.UTC).isoformat(),
        **environment_info(),
    }
    (out_dir / "run.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    return metrics


def shape_metrics(preds: pd.DataFrame) -> pd.DataFrame:
    """Accuracy of the intra-hour shape alone (EUR/MWh), per period.

    ``zero`` is the flat shape; ``naive`` is the D-1 deviation; ``mean_7d`` the
    D-1..D-7 mean deviation; ``ml`` the shape model.
    """
    rows = []
    for period, part in preds.groupby("period"):
        y = part["shape_actual"]
        candidates = {
            "zero": pd.Series(0.0, index=part.index),
            "naive": part["level_naive_shape"] - part["level"],
            "mean_7d": part["level_mean_shape"] - part["level"],
            "ml": part["shape_ml"],
        }
        for name, f in candidates.items():
            m = point_metrics(y, f)
            rows.append({"period": period, "shape": name, "mae": m["mae"], "rmse": m["rmse"]})
    return pd.DataFrame(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="powertrade-forecast-qh", description="15-minute day-ahead price forecast."
    )
    parser.add_argument("--config", default=None, help="platform config YAML")
    parser.add_argument("--qh-config", default=None, help="15-minute forecast config YAML")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    qcfg = load_qh_config(args.qh_config)
    np.random.seed(qcfg.seed)
    hourly = load_market_data(cfg, "hour", with_regime=False)
    qh = load_market_data(cfg, "quarterhour", with_regime=False)
    out = resolve_path(cfg.storage.reports_dir) / "forecasting" / TASK
    metrics = run(hourly, qh, cfg, qcfg, out)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        cols = [
            "period",
            "model",
            "n",
            "mae",
            "rmse",
            "bias",
            "smape_pct",
            "rmae_vs_seasonal_naive",
        ]
        print(metrics[cols].round(3).to_string(index=False))
        print("\nIntra-hour shape only (EUR/MWh)")
        print(pd.read_csv(out / "shape_metrics.csv").round(3).to_string(index=False))
        print("\nDiebold-Mariano, test period")
        print(pd.read_csv(out / "dm_test.csv").round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
