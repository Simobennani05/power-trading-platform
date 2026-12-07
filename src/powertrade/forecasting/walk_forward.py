"""Expanding-window walk-forward evaluation.

For each fold (a calendar month of target times), a fresh model is trained
on every row whose **target value was already published** at the fold's
first forecast origin, then predicts the fold. Training never sees a target
that was unknown at prediction time, and the test rows of a fold are never
in its training set.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from powertrade.config.models import PlatformConfig
from powertrade.data.availability import publication_times
from powertrade.features.feature_engineering import PRICE, FeatureTable
from powertrade.forecasting.benchmarks import Forecaster

logger = logging.getLogger(__name__)


def target_publication(table: FeatureTable, cfg: PlatformConfig) -> pd.Series:
    """Instant at which each target value became public."""
    idx = pd.DatetimeIndex(table.y.index)
    if PRICE in table.realtime_series:
        return pd.Series(idx, index=idx)
    rule = cfg.availability_rules[cfg.series[PRICE].availability]
    return pd.Series(publication_times(idx, rule, cfg.market.timezone), index=idx)


def monthly_folds(
    start: pd.Timestamp, end: pd.Timestamp, tz: str
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Local calendar-month boundaries (as UTC) covering ``[start, end)``."""
    local_start = start.tz_convert(tz)
    cur = pd.Timestamp(year=local_start.year, month=local_start.month, day=1, tz=tz)
    folds = []
    while cur.tz_convert("UTC") < end:
        nxt = cur + pd.offsets.MonthBegin(1)
        folds.append((max(cur.tz_convert("UTC"), start), min(nxt.tz_convert("UTC"), end)))
        cur = nxt
    return folds


@dataclass
class WalkForwardResult:
    predictions: pd.Series
    last_model: Forecaster | None
    fit_seconds: float
    n_folds: int


def walk_forward(
    table: FeatureTable,
    factory: Callable[[], Forecaster],
    folds: list[tuple[pd.Timestamp, pd.Timestamp]],
    cfg: PlatformConfig,
    min_train_rows: int = 24 * 90,
) -> WalkForwardResult:
    """Run an expanding-window walk-forward over ``folds`` of target time."""
    published = pd.DatetimeIndex(target_publication(table, cfg))
    target_ts = pd.DatetimeIndex(table.y.index)
    origins = pd.DatetimeIndex(table.origin)
    preds = pd.Series(np.nan, index=target_ts, name="forecast")
    model: Forecaster | None = None
    total_fit = 0.0
    used = 0
    for start, end in folds:
        test = (target_ts >= start) & (target_ts < end)
        if not test.any():
            continue
        first_origin = origins[test].min()
        train = np.asarray(published <= first_origin) & ~test
        train &= np.asarray(target_ts < start)
        if train.sum() < min_train_rows:
            logger.warning("fold %s: only %d training rows; skipped", start.date(), train.sum())
            continue
        model = factory()
        t0 = time.perf_counter()
        model.fit(table.X[train], table.y[train])
        total_fit += time.perf_counter() - t0
        preds[test] = model.predict(table.X[test])
        used += 1
    return WalkForwardResult(
        predictions=preds, last_model=model, fit_seconds=total_fit, n_folds=used
    )


def permutation_importance(
    model: Forecaster,
    X: pd.DataFrame,
    y: pd.Series,
    n_repeats: int,
    seed: int,
) -> pd.DataFrame:
    """Increase in MAE when each feature is shuffled (mean and std over repeats)."""
    rng = np.random.default_rng(seed)
    base = float(np.mean(np.abs(y.to_numpy() - model.predict(X))))
    rows = []
    for col in X.columns:
        deltas = []
        for _ in range(n_repeats):
            shuffled = X.copy()
            shuffled[col] = rng.permutation(shuffled[col].to_numpy())
            deltas.append(float(np.mean(np.abs(y.to_numpy() - model.predict(shuffled)))) - base)
        rows.append(
            {
                "feature": col,
                "mae_increase": float(np.mean(deltas)),
                "mae_increase_std": float(np.std(deltas)),
            }
        )
    return pd.DataFrame(rows).sort_values("mae_increase", ascending=False)
