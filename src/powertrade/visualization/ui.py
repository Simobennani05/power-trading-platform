"""Streamlit helpers shared by all pages: context, labels, messages, footer."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from powertrade.backtest.run import BacktestConfig, load_backtest_config
from powertrade.config import PlatformConfig, load_config, resolve_path
from powertrade.trading.experiment import (
    TradingConfig,
    load_trading_config,
)
from powertrade.trading.experiment import (
    quarter_hour_forecasts as _qh_forecasts,
)
from powertrade.visualization import loaders, theme

# Environment variables that point the dashboard at other configuration files
# (for example a copy whose storage paths point at downloaded CI outputs).
ENV_CONFIG = "POWERTRADE_CONFIG"
ENV_TRADING = "POWERTRADE_TRADING_CONFIG"
ENV_BACKTEST = "POWERTRADE_BACKTEST_CONFIG"

# How each number was produced. Shown next to every result.
LABELS = {
    "actual": "Actual: published market data",
    "forecast": "Forecast: out-of-sample, walk-forward, information at D-1 12:00",
    "simulated": "Simulated: strategy P&L from forecasts, settled at realised prices, after costs",
    "perfect_foresight": "Perfect foresight: uses realised prices, an upper bound, not tradeable",
}

COMMANDS = {
    "data": "powertrade-data",
    "forecast": "powertrade-forecast",
    "trading": "powertrade-trading",
    "backtest": "powertrade-backtest",
}


@dataclass(frozen=True)
class Context:
    cfg: PlatformConfig
    trading: TradingConfig
    backtest: BacktestConfig
    paths: loaders.Paths

    @property
    def tz(self) -> str:
        return self.cfg.market.timezone


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


@st.cache_resource
def context() -> Context:
    cfg = load_config(_env_path(ENV_CONFIG))
    return Context(
        cfg=cfg,
        trading=load_trading_config(_env_path(ENV_TRADING)),
        backtest=load_backtest_config(_env_path(ENV_BACKTEST)),
        paths=loaders.Paths.from_config(cfg),
    )


# Cached loaders. Arguments are hashable, so Streamlit caches per file.
@st.cache_data(show_spinner=False)
def market(resolution: str, columns: tuple[str, ...] | None = None) -> pd.DataFrame | None:
    return loaders.market(context().paths, resolution, list(columns) if columns else None)


@st.cache_data(show_spinner=False)
def forecast_file(task: str, name: str) -> pd.DataFrame | None:
    return loaders.forecast_file(context().paths, task, name)


@st.cache_data(show_spinner=False)
def trading_file(*parts: str) -> pd.DataFrame | None:
    return loaders.trading_file(context().paths, *parts)


@st.cache_data(show_spinner=False)
def backtest_daily() -> pd.DataFrame | None:
    return loaders.backtest_daily(context().paths)


@st.cache_data(show_spinner=False)
def backtest_file(name: str) -> pd.DataFrame | None:
    return loaders.backtest_file(context().paths, name)


def header(title: str, intro: str, labels: tuple[str, ...] = ()) -> None:
    st.title(title)
    st.markdown(intro)
    if labels:
        st.caption("  \n".join(LABELS[k] for k in labels))


def missing(what: str, step: str) -> None:
    """Say which pipeline command produces a missing output."""
    st.info(f"No {what} found yet. Run `{COMMANDS[step]}` first, then reload this page.")


def chart(fig: go.Figure, key: str | None = None) -> None:
    st.plotly_chart(fig, width="stretch", key=key, config={"displaylogo": False})


def table(frame: pd.DataFrame, **kwargs: Any) -> None:
    """Data table; money columns (``*_eur``) get thousands separators, no decimals."""
    config = {
        col: st.column_config.NumberColumn(format="%,.0f")
        for col in frame.columns
        if str(col).endswith("_eur") and pd.api.types.is_numeric_dtype(frame[col])
    }
    st.dataframe(frame, width="stretch", column_config=config or None, **kwargs)


def footer() -> None:
    st.divider()
    st.caption(theme.ATTRIBUTION)


def eur(value: float) -> str:
    if pd.isna(value):
        return "n/a"
    return f"EUR {value:,.0f}"


@st.cache_data(show_spinner=False)
def trading_predictions() -> pd.DataFrame | None:
    """Hourly forecasts used by the trading study (path from the trading config)."""
    path = resolve_path(context().trading.forecasts.predictions)
    return pd.read_parquet(path) if path.exists() else None


@st.cache_data(show_spinner=False)
def quarter_hour_forecasts() -> dict[str, pd.Series]:
    """15-minute model forecasts used by the trading study (``qh_<model>``)."""
    return _qh_forecasts(context().trading)
