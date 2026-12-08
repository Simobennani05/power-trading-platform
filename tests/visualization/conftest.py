"""Synthetic pipeline outputs for the dashboard tests.

The outputs are produced by the real Phase 4 and Phase 5 commands on a short
synthetic market (three weeks of hourly products, two weeks of 15-minute
products), so the dashboard is tested against files in their true format.
The numbers mean nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from powertrade.backtest.run import main as backtest_main
from powertrade.config import load_config
from powertrade.data import validation
from powertrade.data.availability import day_ahead_decision_time
from powertrade.data.store import ParquetStore
from powertrade.forecasting.evaluation import dm_table, metrics_table, monthly_mae
from powertrade.trading.experiment import main as trading_main

ROOT = Path(__file__).resolve().parents[2]
MODELS = ["xgboost", "expert_arx", "seasonal_naive"]
TZ = "Europe/Berlin"


def _market(rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    idx = pd.date_range(
        "2025-06-01T22:00Z",
        "2025-10-15T22:00Z",
        freq="15min",
        inclusive="left",
        name="timestamp_utc",
    )
    n = len(idx)
    hour = idx.tz_convert(TZ).hour.to_numpy()
    hourly = 70 + 30 * np.sin(2 * np.pi * (hour - 6) / 24) + np.repeat(rng.normal(0, 15, n // 4), 4)
    qh_regime = idx >= pd.Timestamp("2025-09-30T22:00Z")
    price = hourly + np.where(qh_regime, rng.normal(0, 5, n), 0.0)
    qh = pd.DataFrame(
        {
            "price_da": price,
            "load_forecast": 50_000 + rng.normal(0, 900, n),
            "residual_load": 30_000 + rng.normal(0, 5_000, n),
            "load": 50_000 + rng.normal(0, 900, n),
            "wind_onshore": 10_000 + rng.normal(0, 3_000, n),
            "wind_offshore": 3_000 + rng.normal(0, 500, n),
            "solar": np.clip(rng.normal(5_000, 4_000, n), 0, None),
            "id_aep": price + rng.normal(1, 10, n),
        },
        index=idx,
    )
    hr = qh.groupby(idx.floor("h")).mean()
    hr.index.name = "timestamp_utc"
    return qh, hr


def _forecasting(out: Path, hourly: pd.DataFrame, rng: np.random.Generator) -> Path:
    idx = hourly.index[hourly.index < pd.Timestamp("2025-09-30T22:00Z")]
    preds = pd.DataFrame({"actual": hourly.loc[idx, "price_da"]})
    preds["reference"] = preds["actual"].shift(24).bfill()
    for m in MODELS:
        preds[m] = preds["actual"] + rng.normal(0, 15, len(idx))
    days = preds.index.tz_convert(TZ).date
    preds["origin_utc"] = [day_ahead_decision_time(d, TZ) for d in days]
    preds["period"] = np.where(idx < pd.Timestamp("2025-08-31T22:00Z"), "validation", "test")
    task = out / "forecasting" / "day_ahead"
    task.mkdir(parents=True)
    preds.to_parquet(task / "predictions.parquet")
    metrics = metrics_table(preds, MODELS)
    metrics.insert(0, "task", "day_ahead")
    metrics.to_csv(task / "metrics.csv", index=False)
    monthly_mae(preds, MODELS, TZ).to_csv(task / "monthly_mae.csv")
    dm_table(preds[preds["period"] == "test"], MODELS, TZ).to_csv(task / "dm_test.csv", index=False)
    pd.DataFrame(
        {"model": "xgboost", "kind": "native", "feature": ["hour", "price_d1"], "value": [0.7, 0.3]}
    ).to_csv(task / "feature_importance.csv", index=False)
    (task / "run.json").write_text(json.dumps({"task": "day_ahead", "description": "synthetic"}))
    return task / "predictions.parquet"


@pytest.fixture(scope="session")
def dashboard_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Config files (as environment variables) pointing at complete synthetic outputs."""
    root = tmp_path_factory.mktemp("dashboard")
    rng = np.random.default_rng(0)
    qh, hr = _market(rng)
    store = ParquetStore(root / "processed")
    store.write(qh, "quarterhour", {})
    store.write(hr, "hour", {})

    base = yaml.safe_load((ROOT / "config" / "default.yaml").read_text())
    base["storage"].update(
        raw_dir=str(root / "raw"),
        processed_dir=str(root / "processed"),
        reports_dir=str(root / "reports"),
    )
    (root / "default.yaml").write_text(yaml.safe_dump(base))
    preds_path = _forecasting(root / "reports", hr, rng)

    trading = yaml.safe_load((ROOT / "config" / "trading.yaml").read_text())
    trading["forecasts"]["predictions"] = str(preds_path)
    trading["periods"].update(
        test_start="2025-09-10",
        test_end="2025-10-01",
        quarter_hour_start="2025-10-01",
        quarter_hour_end="2025-10-14",
    )
    trading["strategy_b"]["min_train_days"] = 14
    (root / "trading.yaml").write_text(yaml.safe_dump(trading))

    backtest = yaml.safe_load((ROOT / "config" / "backtest.yaml").read_text())
    backtest["periods"].update(
        main_start="2025-09-10",
        main_end="2025-10-01",
        quarter_hour_start="2025-10-01",
        quarter_hour_end="2025-10-14",
    )
    (root / "backtest.yaml").write_text(yaml.safe_dump(backtest))

    args = ["--config", str(root / "default.yaml"), "--trading-config", str(root / "trading.yaml")]
    assert trading_main(args) == 0
    assert backtest_main([*args, "--backtest-config", str(root / "backtest.yaml")]) == 0

    cfg = load_config(root / "default.yaml")
    for resolution, minutes, frame in (("hour", 60, hr), ("quarterhour", 15, qh)):
        series = [
            validation.check_series(k, frame[k], cfg.series[k], cfg.market, minutes, "test")
            for k in frame.columns
            if k in cfg.series
        ]
        validation.new_report(resolution, frame.index[0], frame.index[-1], series).write(
            root / "reports" / "data_quality"
        )
    return {
        "POWERTRADE_CONFIG": str(root / "default.yaml"),
        "POWERTRADE_TRADING_CONFIG": str(root / "trading.yaml"),
        "POWERTRADE_BACKTEST_CONFIG": str(root / "backtest.yaml"),
    }


@pytest.fixture
def empty_env(tmp_path: Path) -> dict[str, str]:
    """Config pointing at empty storage: every page must explain what to run."""
    base = yaml.safe_load((ROOT / "config" / "default.yaml").read_text())
    base["storage"].update(
        raw_dir=str(tmp_path / "raw"),
        processed_dir=str(tmp_path / "processed"),
        reports_dir=str(tmp_path / "reports"),
    )
    (tmp_path / "default.yaml").write_text(yaml.safe_dump(base))
    trading = yaml.safe_load((ROOT / "config" / "trading.yaml").read_text())
    trading["forecasts"]["predictions"] = str(tmp_path / "none.parquet")
    (tmp_path / "trading.yaml").write_text(yaml.safe_dump(trading))
    return {
        "POWERTRADE_CONFIG": str(tmp_path / "default.yaml"),
        "POWERTRADE_TRADING_CONFIG": str(tmp_path / "trading.yaml"),
    }
