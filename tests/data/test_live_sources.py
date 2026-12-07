"""Live checks against the real public APIs (skipped unless RUN_LIVE=1).

They verify the endpoint contracts the clients rely on, on a small real
window around the October 2024 DST change.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from powertrade.config import PlatformConfig
from powertrade.data.data_loader import build_dataset, make_clients
from powertrade.data.netztransparenz_client import credentials_from_env
from powertrade.data.timeutils import delivery_day_bounds_utc

pytestmark = pytest.mark.live

DAY = dt.date(2024, 10, 27)


def test_smard_price_and_load_live(cfg: PlatformConfig) -> None:
    result = build_dataset(cfg, DAY, DAY + dt.timedelta(days=2), keys=["price_da", "load"])
    hour = result.frames["hour"]
    assert len(hour) == 49  # 25 h + 24 h
    assert hour["price_da"].notna().all() and hour["load"].notna().all()
    assert 20_000 < hour["load"].mean() < 90_000  # German load in MW
    assert result.metadata["hour"]["series"]["price_da"]["source"] == "smard"


def test_smard_matches_energy_charts_price_live(cfg: PlatformConfig) -> None:
    clients = make_clients(cfg)
    start, end = delivery_day_bounds_utc(DAY, DAY + dt.timedelta(days=1))
    smard, _ = clients.smard.fetch(4169, "DE-LU", "hour", start, end)
    ec, _, _ = clients.energy_charts.fetch("price", "DE-LU", start, end)
    pd.testing.assert_series_equal(smard.rename("p"), ec.rename("p"), check_freq=False)


def test_smard_hourly_is_mean_of_quarter_hours_after_mtu_change(cfg: PlatformConfig) -> None:
    clients = make_clients(cfg)
    start, end = delivery_day_bounds_utc(dt.date(2025, 10, 6), dt.date(2025, 10, 7))
    hourly, _ = clients.smard.fetch(4169, "DE-LU", "hour", start, end)
    qh, _ = clients.smard.fetch(4169, "DE-LU", "quarterhour", start, end)
    means = qh.groupby(pd.DatetimeIndex(qh.index).floor("h")).mean()
    assert (means - hourly).abs().max() < 0.011
    distinct = qh.groupby(pd.DatetimeIndex(qh.index).floor("h")).nunique()
    assert (distinct > 1).mean() > 0.5


def test_energy_charts_cross_border_live(cfg: PlatformConfig) -> None:
    result = build_dataset(cfg, DAY, DAY + dt.timedelta(days=1), keys=["net_import_commercial"])
    s = result.frames["hour"]["net_import_commercial"]
    assert s.notna().mean() > 0.9
    assert s.abs().max() < 30_000  # MW, physically plausible for Germany


@pytest.mark.skipif(credentials_from_env() is None, reason="NTP credentials not set")
def test_netztransparenz_idaep_live(cfg: PlatformConfig) -> None:
    result = build_dataset(cfg, DAY, DAY + dt.timedelta(days=1), keys=["id_aep"])
    s = result.frames["quarterhour"]["id_aep"]
    assert len(s) == 100 and s.notna().mean() > 0.9
