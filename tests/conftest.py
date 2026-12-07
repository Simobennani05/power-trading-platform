"""Shared fixtures: config with temporary storage, fake HTTP sessions."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests

from powertrade.config import PlatformConfig, load_config

FIXTURES = Path(__file__).parent / "fixtures"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("RUN_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="live API test; set RUN_LIVE=1 to run")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def cfg(tmp_path: Path) -> PlatformConfig:
    """Default config with storage redirected to a temporary directory."""
    base = load_config()
    storage = base.storage.model_copy(
        update={
            "raw_dir": str(tmp_path / "raw"),
            "processed_dir": str(tmp_path / "processed"),
            "reports_dir": str(tmp_path / "reports"),
        }
    )
    http = base.http.model_copy(update={"min_interval_s": 0.0, "backoff_base_s": 0.0})
    return base.model_copy(update={"storage": storage, "http": http})


def make_response(
    status: int,
    body: bytes | str | dict[str, Any],
    url: str = "",
    headers: dict[str, str] | None = None,
) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    if isinstance(body, dict):
        body = json.dumps(body)
    resp._content = body.encode() if isinstance(body, str) else body
    resp.url = url
    resp.headers.update(headers or {})
    return resp


Handler = Callable[[str, str, dict[str, Any]], requests.Response]


class FakeSession:
    """Routes requests to a handler and records every call."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append((method, url, kwargs))
        return self.handler(method, url, kwargs)
