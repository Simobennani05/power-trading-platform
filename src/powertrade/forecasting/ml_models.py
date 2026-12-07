"""Machine-learning forecasters: Random Forest, LightGBM, XGBoost.

Hyperparameters come from ``config/forecasting.yaml``; seeds are fixed so a
run is reproducible on the same hardware and library versions.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from powertrade.forecasting.benchmarks import Forecaster


class SklearnLikeForecaster(Forecaster):
    """Wraps any estimator with ``fit``/``predict`` and native importances."""

    def __init__(self, name: str, estimator: Any) -> None:
        self.name = name
        self.estimator = estimator
        self.columns: list[str] = []

    def fit(self, X: pd.DataFrame, y: pd.Series) -> SklearnLikeForecaster:
        self.columns = list(X.columns)
        self.estimator.fit(X.to_numpy(dtype="float64"), y.to_numpy(dtype="float64"))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(
            self.estimator.predict(X[self.columns].to_numpy(dtype="float64")), dtype="float64"
        )

    def feature_importance(self) -> pd.Series | None:
        imp = getattr(self.estimator, "feature_importances_", None)
        if imp is None:
            return None
        return pd.Series(np.asarray(imp, dtype="float64"), index=self.columns, name="importance")


def build_ml_model(name: str, params: dict[str, Any], seed: int) -> Forecaster:
    """Factory for the ML models (imports are local to keep start-up light)."""
    if name == "random_forest":
        from sklearn.ensemble import RandomForestRegressor

        return SklearnLikeForecaster(
            name, RandomForestRegressor(random_state=seed, n_jobs=-1, **params)
        )
    if name == "lightgbm":
        from lightgbm import LGBMRegressor

        return SklearnLikeForecaster(
            name,
            LGBMRegressor(
                random_state=seed, n_jobs=-1, verbose=-1, importance_type="gain", **params
            ),
        )
    if name == "xgboost":
        from xgboost import XGBRegressor

        return SklearnLikeForecaster(
            name,
            XGBRegressor(
                random_state=seed, n_jobs=-1, tree_method="hist", importance_type="gain", **params
            ),
        )
    raise KeyError(f"unknown ML model {name!r}")
