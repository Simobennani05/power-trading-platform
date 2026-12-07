"""Save and load trained models with their metadata."""

from __future__ import annotations

import datetime as dt
import json
import platform
import subprocess
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

import joblib

from powertrade.config.loader import PROJECT_ROOT
from powertrade.forecasting.benchmarks import Forecaster

_PACKAGES = ("numpy", "pandas", "scikit-learn", "lightgbm", "xgboost", "pyarrow")


def git_commit() -> dict[str, Any]:
    """Current git commit and whether the working tree is dirty (if available)."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        )
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}
    return {"commit": commit, "dirty": dirty}


def environment_info() -> dict[str, Any]:
    versions: dict[str, str | None] = {}
    for pkg in _PACKAGES:
        try:
            versions[pkg] = importlib_metadata.version(pkg)
        except importlib_metadata.PackageNotFoundError:
            versions[pkg] = None
    return {"python": platform.python_version(), "packages": versions, **git_commit()}


def save_model(model: Forecaster, directory: Path, name: str, meta: dict[str, Any]) -> Path:
    """Write ``<name>.joblib`` and ``<name>.json`` (metadata) into ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.joblib"
    joblib.dump(model, path, compress=3)
    payload = {"saved_utc": dt.datetime.now(dt.UTC).isoformat(), **environment_info(), **meta}
    (directory / f"{name}.json").write_text(
        json.dumps(payload, indent=2, default=str), encoding="utf-8"
    )
    return path


def load_model(path: Path) -> Forecaster:
    """Load a model saved by :func:`save_model` (only load files you created)."""
    model = joblib.load(path)
    if not isinstance(model, Forecaster):
        raise TypeError(f"{path} does not contain a Forecaster")
    return model
