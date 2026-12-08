"""15-minute forecast: shape features, look-ahead protection and the runner."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from powertrade.config import PlatformConfig
from powertrade.data.availability import publication_times
from powertrade.data.timeutils import delivery_day_bounds_utc
from powertrade.features.quarter_hour import build_shape_table, deviation_from_hour, hourly_mean
from powertrade.forecasting.quarter_hour import (
    MODELS,
    QHPeriods,
    last_complete_day,
    load_qh_config,
    naive_forecasts,
    run,
)
from powertrade.trading.experiment import load_trading_config, quarter_hour_forecasts

REGIME = dt.date(2025, 10, 1)
QUARTER_SHAPE = np.array([-4.0, -1.5, 1.5, 4.0])  # rising within each hour (test input)


def synthetic_qh(start: str = "2025-06-01", end: str = "2026-02-01", seed: int = 0) -> pd.DataFrame:
    """Hourly pattern plus, from the regime start, a fixed intra-hour shape (test input only)."""
    idx = pd.date_range(start, end, freq="15min", tz="UTC", inclusive="left", name="timestamp_utc")
    rng = np.random.default_rng(seed)
    local = idx.tz_convert("Europe/Berlin")
    hour = local.hour.to_numpy()
    quarter = (local.minute // 15).to_numpy()
    n_hours = len(idx) // 4
    level = 80 + 25 * np.sin(2 * np.pi * hour / 24) + np.repeat(rng.normal(0, 4, n_hours), 4)
    regime = np.asarray(local.date >= REGIME)
    price = level + np.where(regime, QUARTER_SHAPE[quarter] + rng.normal(0, 1, len(idx)), 0.0)
    return pd.DataFrame(
        {
            "price_da": price,
            "load_forecast": 50_000
            + 8_000 * np.sin(2 * np.pi * hour / 24)
            + 200 * quarter
            + rng.normal(0, 100, len(idx)),
            "residual_load": 30_000 + rng.normal(0, 800, len(idx)),
        },
        index=idx,
    )


def hourly_from(qh: pd.DataFrame) -> pd.DataFrame:
    out = qh.groupby(pd.DatetimeIndex(qh.index).floor("h")).mean()
    out.index.name = "timestamp_utc"
    return out


def corrupt_after(frame: pd.DataFrame, cfg: PlatformConfig, origin: pd.Timestamp) -> pd.DataFrame:
    out = frame.copy()
    idx = pd.DatetimeIndex(frame.index)
    for col in frame:
        rule = cfg.availability_rules[cfg.series[col].availability]
        out.loc[np.asarray(publication_times(idx, rule) > origin), col] = 1e12
    return out


def test_deviation_sums_to_zero_within_each_hour() -> None:
    qh = synthetic_qh("2025-10-05", "2025-10-07")
    dev = deviation_from_hour(qh["price_da"])
    sums = dev.groupby(pd.DatetimeIndex(dev.index).floor("h")).sum()
    assert np.allclose(sums, 0.0)
    partial = qh["price_da"].copy()
    partial.iloc[1] = np.nan  # an incomplete hour has no mean
    assert hourly_mean(partial).iloc[:4].isna().all()


def test_shape_table_covers_regime_only_and_passes_guard(cfg: PlatformConfig) -> None:
    table = build_shape_table(synthetic_qh(), cfg, regime_start=REGIME)
    local_days = pd.DatetimeIndex(table.X.index).tz_convert("Europe/Berlin").date
    # D-7 lags need seven regime days, so the first rows are from 2025-10-08.
    assert min(local_days) == dt.date(2025, 10, 8)
    assert table.X.notna().all().all()
    assert set(table.X["quarter"]) == {0, 1, 2, 3}
    origin_local = pd.DatetimeIndex(table.origin).tz_convert("Europe/Berlin")
    assert set(origin_local.hour) == {12}


@pytest.mark.parametrize(
    "day", [dt.date(2025, 10, 26), dt.date(2025, 10, 27), dt.date(2025, 11, 15)]
)
def test_shape_features_ignore_post_origin_data(cfg: PlatformConfig, day: dt.date) -> None:
    qh = synthetic_qh()
    clean = build_shape_table(qh, cfg, regime_start=REGIME)
    start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1))
    rows = (clean.X.index >= start) & (clean.X.index < end)
    assert rows.sum() in (92, 96, 100)  # 23-, 24- or 25-hour day
    origin = clean.origin[rows].iloc[0]
    corrupted = build_shape_table(corrupt_after(qh, cfg, origin), cfg, regime_start=REGIME)
    pd.testing.assert_frame_equal(clean.X[rows], corrupted.X.loc[clean.X.index[rows]])


def test_naive_forecasts_use_previous_day_and_week() -> None:
    qh = synthetic_qh("2025-11-01", "2025-11-20")
    fc = naive_forecasts(qh["price_da"], "Europe/Berlin")
    t = pd.Timestamp("2025-11-15T10:45Z")
    assert fc.loc[t, "naive"] == qh.loc[t - pd.Timedelta(days=1), "price_da"]
    assert fc.loc[t, "seasonal_naive"] == qh.loc[t - pd.Timedelta(days=7), "price_da"]


def test_last_complete_day_ignores_a_partial_day() -> None:
    qh = synthetic_qh("2025-11-01", "2025-11-05")
    assert last_complete_day(qh["price_da"], "Europe/Berlin") == dt.date(2025, 11, 4)
    qh.loc[pd.Timestamp("2025-11-04T12:00Z"), "price_da"] = np.nan
    assert last_complete_day(qh["price_da"], "Europe/Berlin") == dt.date(2025, 11, 3)


def test_run_end_to_end_learns_the_shape(cfg: PlatformConfig, tmp_path: Path) -> None:
    qh = synthetic_qh()
    base = load_qh_config()
    qcfg = base.model_copy(
        update={
            "periods": QHPeriods(
                level_train_start=dt.date(2025, 6, 1),
                regime_start=REGIME,
                validation_start=dt.date(2025, 11, 1),
                test_start=dt.date(2025, 12, 1),
                end=None,
            ),
            "min_shape_train_days": 14,
            "level_model": base.level_model.model_copy(update={"params": {"n_estimators": 60}}),
            "shape_model": base.shape_model.model_copy(update={"params": {"n_estimators": 80}}),
        }
    )
    metrics = run(hourly_from(qh), qh, cfg, qcfg, tmp_path)
    test = metrics[metrics["period"] == "test"].set_index("model")
    assert set(test.index) == set(MODELS)
    # The fixed intra-hour shape is learnable: adding it beats a flat hour.
    assert test.loc["level_ml_shape", "mae"] < test.loc["level_flat", "mae"]
    shape = pd.read_csv(tmp_path / "shape_metrics.csv")
    s = shape[shape["period"] == "test"].set_index("shape")["mae"]
    assert s["ml"] < s["zero"]
    preds = pd.read_parquet(tmp_path / "predictions.parquet")
    assert (pd.DatetimeIndex(preds["origin_utc"]) < preds.index).all()
    assert preds.index.min() >= pd.Timestamp("2025-10-31T23:00Z")
    for name in (
        "metrics.csv",
        "monthly_mae.csv",
        "dm_test.csv",
        "feature_importance.csv",
        "run.json",
    ):
        assert (tmp_path / name).exists()


def test_trading_reads_quarter_hour_forecasts(tmp_path: Path) -> None:
    tcfg = load_trading_config()
    missing = tcfg.model_copy(
        update={
            "forecasts": tcfg.forecasts.model_copy(
                update={"quarter_hour_predictions": str(tmp_path / "none.parquet")}
            )
        }
    )
    assert quarter_hour_forecasts(missing) == {}
    idx = pd.date_range("2026-01-01T23:00Z", periods=4, freq="15min", tz="UTC")
    pd.DataFrame(
        {"level_ml_shape": [1.0, 2.0, np.nan, 4.0], "level_flat": 1.0}, index=idx
    ).to_parquet(tmp_path / "p.parquet")
    present = tcfg.model_copy(
        update={
            "forecasts": tcfg.forecasts.model_copy(
                update={"quarter_hour_predictions": str(tmp_path / "p.parquet")}
            )
        }
    )
    fc = quarter_hour_forecasts(present)
    assert list(fc) == ["qh_level_ml_shape", "qh_level_flat"]
    assert len(fc["qh_level_ml_shape"]) == 3  # missing values dropped, never filled
