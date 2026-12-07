"""Smoke tests: every dashboard page renders without an exception.

Run against synthetic outputs in the true file formats, against empty storage,
and (in CI, when ``POWERTRADE_DASHBOARD_REAL=1``) against the real outputs of
the trading workflow.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[2] / "app" / "dashboard.py"
PAGES = ["market", "forecasting", "strategies", "battery", "backtest", "quality"]


def _run(page: str, env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> AppTest:
    for key in ("POWERTRADE_CONFIG", "POWERTRADE_TRADING_CONFIG", "POWERTRADE_BACKTEST_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    at.switch_page(f"views/{page}.py")
    at.run()
    return at


def _caches_cleared() -> None:
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_with_outputs(
    page: str, dashboard_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _caches_cleared()
    at = _run(page, dashboard_env, monkeypatch)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert "Data: Bundesnetzagentur | SMARD.de" in " ".join(c.value for c in at.caption)
    if page != "quality":
        assert len(at.get("plotly_chart")) > 0


@pytest.mark.parametrize("page", PAGES)
def test_page_explains_missing_outputs(
    page: str, empty_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _caches_cleared()
    at = _run(page, empty_env, monkeypatch)
    assert not at.exception, [e.value for e in at.exception]
    messages = " ".join(i.value for i in at.info)
    assert "Run `powertrade-" in messages


def test_battery_page_reoptimises_a_day(
    dashboard_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _caches_cleared()
    at = _run("battery", dashboard_env, monkeypatch)
    tables = at.dataframe
    live = [t.value for t in tables if "schedule from" in (t.value.index.names or [])]
    assert live, "the live re-optimisation table is missing"
    result = live[0]
    assert "perfect_foresight" in result.index
    # A forecast-driven schedule can never beat perfect foresight on the same day.
    assert (result["pnl_eur"] <= result.loc["perfect_foresight", "pnl_eur"] + 1e-6).all()


@pytest.mark.skipif(
    os.environ.get("POWERTRADE_DASHBOARD_REAL") != "1",
    reason="needs real pipeline outputs (set in the CI trading workflow)",
)
@pytest.mark.parametrize("page", PAGES)
def test_page_renders_on_real_outputs(page: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _caches_cleared()
    at = _run(page, {}, monkeypatch)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
