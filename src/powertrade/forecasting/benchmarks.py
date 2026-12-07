"""Statistical benchmarks: naive, seasonal naive, linear regression, expert ARX.

All models share the small :class:`Forecaster` interface (``fit``/``predict``
on feature frames) so the walk-forward engine treats them identically.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


class Forecaster(ABC):
    """Minimal model interface."""

    name: str = "forecaster"

    @abstractmethod
    def fit(self, X: pd.DataFrame, y: pd.Series) -> Forecaster: ...

    @abstractmethod
    def predict(self, X: pd.DataFrame) -> np.ndarray: ...

    def feature_importance(self) -> pd.Series | None:
        """Model-native importance, if the model has one."""
        return None


class ColumnForecaster(Forecaster):
    """Forecast equals one feature column (a known past value). No fitting."""

    def __init__(self, column: str, name: str) -> None:
        self.column = column
        self.name = name

    def fit(self, X: pd.DataFrame, y: pd.Series) -> ColumnForecaster:
        if self.column not in X:
            raise KeyError(f"{self.name} needs feature {self.column!r}")
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return X[self.column].to_numpy(dtype="float64")


def naive(task_kind: str, horizon_hours: int = 1) -> ColumnForecaster:
    """Persistence: the most recent known value of the same hour.

    Day-ahead: the price of the same local hour on D-1. Hours-ahead: the
    price ``h`` hours before the target.
    """
    col = "price_d1_same_hour" if task_kind == "day_ahead" else f"price_lag_{horizon_hours}"
    return ColumnForecaster(col, "naive")


def seasonal_naive(task_kind: str, horizon_hours: int = 1) -> ColumnForecaster:
    """Same hour one week earlier."""
    lag = max(168, horizon_hours)
    col = "price_d7_same_hour" if task_kind == "day_ahead" else f"price_lag_{lag}"
    return ColumnForecaster(col, "seasonal_naive")


class LinearForecaster(Forecaster):
    """Ridge regression on standardised features (all features of the task)."""

    name = "linear"

    def __init__(self, alpha: float = 1.0) -> None:
        self.model = Pipeline([("scale", StandardScaler()), ("ridge", Ridge(alpha=alpha))])
        self.columns: list[str] = []

    def fit(self, X: pd.DataFrame, y: pd.Series) -> LinearForecaster:
        self.columns = list(X.columns)
        self.model.fit(X.to_numpy(dtype="float64"), y.to_numpy(dtype="float64"))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict(X[self.columns].to_numpy(dtype="float64")))

    def feature_importance(self) -> pd.Series:
        coef = self.model.named_steps["ridge"].coef_
        return pd.Series(np.abs(coef), index=self.columns, name="abs_std_coef")


class ExpertARX(Forecaster):
    """Expert autoregressive model with exogenous inputs, one OLS per local hour.

    The standard benchmark of the electricity-price-forecasting literature
    (Ziel and Weron, 2018; Lago et al., 2021): for each hour of the day,

    p(d,h) = b0 + b1 p(d-1,h) + b2 p(d-2,h) + b3 p(d-7,h) + b4 min p(d-1)
             + b5 max p(d-1) + b6 p(d-1,23) + b7 load_fc(d,h) + weekday dummies

    For hours-ahead tasks the same structure uses the available lags
    (h, 24, 168 hours) and rolling statistics.
    """

    name = "expert_arx"

    DAY_AHEAD_INPUTS = (
        "price_d1_same_hour",
        "price_d2_same_hour",
        "price_d7_same_hour",
        "price_d1_min",
        "price_d1_max",
        "price_d1_last_hour",
        "load_forecast",
    )

    def __init__(self) -> None:
        self.models: dict[int, LinearRegression] = {}
        self.inputs: list[str] = []

    def _design(self, X: pd.DataFrame) -> np.ndarray:
        dummies = np.stack([(X["dow"] == d).to_numpy() for d in (0, 5, 6)], axis=1)
        return np.hstack([X[self.inputs].to_numpy(dtype="float64"), dummies.astype("float64")])

    def _select_inputs(self, X: pd.DataFrame) -> list[str]:
        if "price_d1_same_hour" in X:
            return [c for c in self.DAY_AHEAD_INPUTS if c in X]
        lags = sorted(
            (int(c.rsplit("_", 1)[1]) for c in map(str, X.columns) if c.startswith("price_lag_")),
        )
        cols = [f"price_lag_{lags[0]}"] + [f"price_lag_{x}" for x in lags if x in (24, 48, 168)]
        cols += [c for c in ("price_mean_24h", "price_std_24h", "load_forecast") if c in X]
        return list(dict.fromkeys(cols))

    def fit(self, X: pd.DataFrame, y: pd.Series) -> ExpertARX:
        self.inputs = self._select_inputs(X)
        design = self._design(X)
        hours = X["hour"].to_numpy()
        target = y.to_numpy(dtype="float64")
        self.models = {}
        for hour in np.unique(hours):
            m = hours == hour
            self.models[int(hour)] = LinearRegression().fit(design[m], target[m])
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        design = self._design(X)
        hours = X["hour"].to_numpy()
        out = np.full(len(X), np.nan)
        for hour, model in self.models.items():
            m = hours == hour
            if m.any():
                out[m] = model.predict(design[m])
        return out


def build_benchmark(
    name: str, params: dict[str, Any], task_kind: str, horizon_hours: int
) -> Forecaster:
    """Factory for the statistical benchmarks."""
    if name == "naive":
        return naive(task_kind, horizon_hours)
    if name == "seasonal_naive":
        return seasonal_naive(task_kind, horizon_hours)
    if name == "linear":
        return LinearForecaster(alpha=float(params.get("alpha", 1.0)))
    if name == "expert_arx":
        return ExpertARX()
    raise KeyError(f"unknown benchmark {name!r}")
