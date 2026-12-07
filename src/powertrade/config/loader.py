"""Load the YAML configuration and fingerprint it for run provenance."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from powertrade.config.models import PlatformConfig

#: Repository root (``src/powertrade/config/loader.py`` -> three levels up).
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"


def load_config(path: str | Path | None = None) -> PlatformConfig:
    """Read and validate a configuration file.

    Args:
        path: YAML file; defaults to ``config/default.yaml`` in the repository.

    Returns:
        The validated :class:`PlatformConfig`.

    Raises:
        FileNotFoundError: if the file does not exist.
        pydantic.ValidationError: if the content is invalid.
    """
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    with cfg_path.open(encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh)
    return PlatformConfig.model_validate(raw)


def config_fingerprint(config: PlatformConfig) -> str:
    """Return a short, stable SHA-256 fingerprint of the configuration."""
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()[:16]


def resolve_path(path: str | Path) -> Path:
    """Resolve a config-relative path against the repository root."""
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p
