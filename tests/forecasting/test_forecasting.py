"""Models, metrics, walk-forward and the experiment runner on controlled inputs."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from powertrade.config import PlatformConfig
from powertrade.features import build_day_ahead_table
from powertrade.forecasting import (
    ExpertARX,
    Forecaster,
    build_benchmark,
    build_ml_model,
    diebold_mariano,
    monthly_folds,
    point_metrics,
    walk_forward,
)
from powertrade.forecasting.experiment import load_forecast_config, run_task
from powertrade.forecasting.registry import load_model, save_model
from powertrade.forecasting.walk_forward import target_publication


def daily_pattern_hourly(
    start: str = "2022-10-01", end: str = "2023-07-01", seed: int = 0
) -> pd.DataFrame:
    """Synthetic prices with a daily shape and a random walk level (test input only)."""
    idx = pd.date_range(start, end, freq="h", tz="UTC", inclusive="left", name="timestamp_utc")
    rng = np.random.default_rng(seed)
    hour = idx.tz_convert("Europe/Berlin").hour.to_numpy()
    level = np.cumsum(rng.normal(0, 0.5, len(idx)))
    return pd.DataFrame(
        {
            "price_da": 80 + 25 * np.sin(2 * np.pi * hour / 24) + level,
            "load_forecast": 50_000
            + 8_000 * np.sin(2 * np.pi * hour / 24)
            + rng.normal(0, 300, len(idx)),
            "residual_load": 30_000 + rng.normal(0, 800, len(idx)),
        },
        index=idx,
    )


def test_point_metrics_known_values() -> None:
    m = point_metrics([10, 20, -5, 0], [12, 18, -5, 1], reference=[11, 19, -4, 0], mape_min_abs=10)
    assert m["mae"] == pytest.approx((2 + 2 + 0 + 1) / 4)
    assert m["rmse"] == pytest.approx(np.sqrt((4 + 4 + 0 + 1) / 4))
    assert m["mape_n"] == 2 and m["mape_pct"] == pytest.approx(100 * (0.2 + 0.1) / 2)
    # dy = [-1, +1, -1], df = [+1, -1, -1] on non-zero moves: 1 of 3 agree
    assert m["directional_accuracy"] == pytest.approx(1 / 3)


def test_persistence_has_no_directional_view() -> None:
    m = point_metrics([1, 2, 3], [0, 0, 0], reference=[0, 0, 0])
    assert np.isnan(m["directional_accuracy"])


def test_diebold_mariano_detects_better_forecast() -> None:
    idx = pd.date_range(
        "2024-01-01", "2024-04-30", freq="h", tz="Europe/Berlin", inclusive="left"
    ).tz_convert("UTC")  # 120 local days incl. DST
    rng = np.random.default_rng(3)
    y = pd.Series(rng.normal(80, 20, len(idx)), index=idx)
    good = y + rng.normal(0, 2, len(idx))
    bad = y + rng.normal(0, 10, len(idx))
    stat, p, n = diebold_mariano(y, good, bad)
    assert stat < 0 and p < 0.001 and n == 120
    stat2, p2, _ = diebold_mariano(y, good, good)
    assert np.isnan(stat2) or p2 > 0.5


def test_expert_arx_recovers_linear_structure() -> None:
    rng = np.random.default_rng(0)
    n = 24 * 200
    X = pd.DataFrame({c: rng.normal(0, 1, n) for c in ExpertARX.DAY_AHEAD_INPUTS})
    X["hour"] = np.tile(np.arange(24), 200)
    X["dow"] = np.repeat(np.arange(200) % 7, 24)
    y = pd.Series(3 * X["price_d1_same_hour"] + 2 * X["load_forecast"] + X["hour"])
    model = ExpertARX().fit(X, y)
    assert np.abs(model.predict(X) - y).max() < 1e-8


def test_benchmarks_and_ml_models_fit_predict() -> None:
    rng = np.random.default_rng(0)
    X = pd.DataFrame(
        rng.normal(size=(500, 4)), columns=["price_d1_same_hour", "price_d7_same_hour", "a", "b"]
    )
    y = pd.Series(2 * X["a"] + X["price_d1_same_hour"])
    assert np.array_equal(
        build_benchmark("naive", {}, "day_ahead", 24).fit(X, y).predict(X),
        X["price_d1_same_hour"].to_numpy(),
    )
    for name, params in (
        ("random_forest", {"n_estimators": 20}),
        ("lightgbm", {"n_estimators": 50}),
        ("xgboost", {"n_estimators": 50}),
    ):
        model = build_ml_model(name, params, seed=1).fit(X, y)
        assert np.mean(np.abs(model.predict(X) - y)) < 0.5
        imp = model.feature_importance()
        assert imp is not None and imp.idxmax() == "a"
        again = build_ml_model(name, params, seed=1).fit(X, y)
        np.testing.assert_allclose(model.predict(X), again.predict(X))  # fixed seeds


class RecordingModel(Forecaster):
    """Records the latest training target time of each fit."""

    name = "recording"
    fits: list[pd.Timestamp] = []

    def fit(self, X: pd.DataFrame, y: pd.Series) -> RecordingModel:
        RecordingModel.fits.append(pd.DatetimeIndex(y.index).max())
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.zeros(len(X))


def test_walk_forward_trains_only_on_published_targets(cfg: PlatformConfig) -> None:
    table = build_day_ahead_table(daily_pattern_hourly(), cfg)
    folds = monthly_folds(
        pd.Timestamp("2023-04-01T00:00+02:00").tz_convert("UTC"),
        pd.Timestamp("2023-07-01T00:00+02:00").tz_convert("UTC"),
        "Europe/Berlin",
    )
    RecordingModel.fits = []
    result = walk_forward(table, RecordingModel, folds, cfg)
    assert result.n_folds == 3
    published = target_publication(table, cfg)
    for (start, _), last_train in zip(folds, RecordingModel.fits, strict=True):
        first_origin = table.origin[(table.y.index >= start)].min()
        assert published.loc[last_train] <= first_origin
        assert last_train < start


def test_registry_roundtrip(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(100, 2)), columns=["a", "b"])
    y = pd.Series(X["a"] * 2)
    model = build_benchmark("linear", {"alpha": 0.1}, "day_ahead", 24).fit(X, y)
    path = save_model(model, tmp_path, "linear", {"task": "t"})
    loaded = load_model(path)
    np.testing.assert_allclose(loaded.predict(X), model.predict(X))
    meta = json.loads((tmp_path / "linear.json").read_text())
    assert meta["task"] == "t" and "packages" in meta


def test_run_task_end_to_end(cfg: PlatformConfig, tmp_path: Path) -> None:
    base = load_forecast_config()
    periods = base.periods.model_copy(
        update={
            "train_start": dt.date(2023, 1, 1),
            "validation_start": dt.date(2023, 4, 1),
            "test_start": dt.date(2023, 5, 1),
            "end": dt.date(2023, 7, 1),
        }
    )
    models = {
        **base.models,
        "lightgbm": {"n_estimators": 50},
        "random_forest": {"n_estimators": 10},
        "xgboost": {"n_estimators": 50},
    }
    fcfg = base.model_copy(update={"periods": periods, "models": models})
    metrics = run_task(
        "day_ahead",
        fcfg.tasks["day_ahead"],
        daily_pattern_hourly(),
        cfg,
        fcfg,
        ["naive", "seasonal_naive", "expert_arx", "lightgbm"],
        tmp_path / "r",
        tmp_path / "m",
    )
    test = metrics[metrics["period"] == "test"].set_index("model")
    assert set(test.index) == {"naive", "seasonal_naive", "expert_arx", "lightgbm"}
    # A model with the daily shape beats persistence of last week's level here.
    assert test.loc["expert_arx", "mae"] < test.loc["seasonal_naive", "mae"]
    preds = pd.read_parquet(tmp_path / "r" / "predictions.parquet")
    assert set(preds["period"]) == {"validation", "test"}
    assert (pd.DatetimeIndex(preds["origin_utc"]) < preds.index).all()
    for name in (
        "metrics.csv",
        "monthly_mae.csv",
        "dm_test.csv",
        "feature_importance.csv",
        "run.json",
    ):
        assert (tmp_path / "r" / name).exists()
    assert (tmp_path / "m" / "day_ahead" / "lightgbm.joblib").exists()
