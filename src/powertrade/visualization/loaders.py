"""Read saved pipeline outputs for the dashboard. No computation of results here.

Every loader returns ``None`` when its file does not exist yet, so a page can
say which command produces it instead of failing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from powertrade.config import PlatformConfig, resolve_path
from powertrade.data.store import ParquetStore


@dataclass(frozen=True)
class Paths:
    processed: Path
    reports: Path

    @classmethod
    def from_config(cls, cfg: PlatformConfig) -> Paths:
        return cls(resolve_path(cfg.storage.processed_dir), resolve_path(cfg.storage.reports_dir))

    @property
    def forecasting(self) -> Path:
        return self.reports / "forecasting"

    @property
    def trading(self) -> Path:
        return self.reports / "trading"

    @property
    def backtest(self) -> Path:
        return self.reports / "backtest"

    @property
    def quality(self) -> Path:
        return self.reports / "data_quality"


def _csv(path: Path, **kwargs: Any) -> pd.DataFrame | None:
    return pd.read_csv(path, **kwargs) if path.exists() else None


def _parquet(path: Path) -> pd.DataFrame | None:
    return pd.read_parquet(path) if path.exists() else None


def market(paths: Paths, resolution: str, columns: list[str] | None = None) -> pd.DataFrame | None:
    store = ParquetStore(paths.processed)
    if not store.exists(resolution):
        return None
    frame = store.read(resolution)
    if columns is not None:
        frame = frame[[c for c in columns if c in frame]]
    return frame


def forecast_tasks(paths: Paths) -> list[str]:
    if not paths.forecasting.exists():
        return []
    return sorted(p.name for p in paths.forecasting.iterdir() if (p / "metrics.csv").exists())


def forecast_file(paths: Paths, task: str, name: str) -> pd.DataFrame | None:
    path = paths.forecasting / task / name
    return _parquet(path) if path.suffix == ".parquet" else _csv(path)


def forecast_run(paths: Paths, task: str) -> dict[str, Any] | None:
    path = paths.forecasting / task / "run.json"
    return json.loads(path.read_text()) if path.exists() else None


def trading_file(paths: Paths, *parts: str) -> pd.DataFrame | None:
    return _csv(paths.trading.joinpath(*parts))


def backtest_daily(paths: Paths) -> pd.DataFrame | None:
    frame = _parquet(paths.backtest / "daily_pnl.parquet")
    if frame is not None:
        frame["day"] = pd.to_datetime(frame["day"])
    return frame


def backtest_file(paths: Paths, name: str) -> pd.DataFrame | None:
    return _csv(paths.backtest / name)


def quality(paths: Paths, resolution: str) -> pd.DataFrame | None:
    return _csv(paths.quality / f"quality_{resolution}.csv")
