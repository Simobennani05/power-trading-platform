"""End-to-end build with a fake network: fetch, clean, validate, store, fallback."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import requests

from powertrade.config import PlatformConfig
from powertrade.data.data_loader import build_dataset, load_market_data, make_clients, save_build
from powertrade.data.errors import SourceUnavailableError
from powertrade.data.store import ParquetStore
from powertrade.data.timeutils import delivery_day_bounds_utc
from tests.conftest import FakeSession, make_response

DAY = dt.date(2024, 10, 27)  # 25-hour delivery day


def week_start_ms(day: dt.date) -> int:
    monday = day - dt.timedelta(days=day.weekday())
    return int(pd.Timestamp(monday).tz_localize("Europe/Berlin").value // 1_000_000)


def smard_quarterhour_chunk(sid: int, start_ms: int, n: int) -> dict[str, Any]:
    """Controlled test chunk: value = sid + position (not market data)."""
    return {
        "meta_data": {},
        "series": [[start_ms + i * 900_000, float(sid + i % 96)] for i in range(n)],
    }


def handler_factory(fail_smard_ids: set[int], ec_price: dict[str, Any] | None = None) -> Any:
    start_ms = week_start_ms(DAY)
    n = 169 * 4

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> requests.Response:
        if "smard.de" in url:
            sid = int(url.split("/chart_data/")[1].split("/", maxsplit=1)[0])
            if sid in fail_smard_ids:
                return make_response(503, "down", url)
            if url.endswith("index_quarterhour.json"):
                return make_response(200, {"timestamps": [start_ms, start_ms + n * 900_000]}, url)
            return make_response(200, smard_quarterhour_chunk(sid, start_ms, n), url)
        if "energy-charts" in url and ec_price is not None:
            return make_response(200, ec_price, url)
        return make_response(404, "", url)

    return handler


def test_build_store_and_reload(cfg: PlatformConfig, tmp_path: Path) -> None:
    session = FakeSession(handler_factory(set()))
    clients = make_clients(cfg, session=session)
    result = build_dataset(
        cfg, DAY, DAY + dt.timedelta(days=1), keys=["price_da", "load"], clients=clients
    )
    hour, qh = result.frames["hour"], result.frames["quarterhour"]
    assert len(hour) == 25 and len(qh) == 100
    # load: SMARD serves MWh per quarter-hour -> mean MW is 4x
    assert qh["load"].iloc[0] == pytest.approx(4 * qh_raw_value(410, qh.index[0]))
    assert result.reports["hour"].status == "ok"
    save_build(cfg, result)
    loaded = load_market_data(cfg, "hour")
    assert set(loaded.columns) == {"price_da", "load", "da_mtu_regime"}
    assert (loaded["da_mtu_regime"] == "hourly_mtu").all()
    meta = ParquetStore(cfg.storage.processed_dir).metadata("hour")
    assert meta["series"]["load"]["unit"] == "MW"
    assert meta["series"]["price_da"]["source"] == "smard"


def qh_raw_value(sid: int, ts: pd.Timestamp) -> float:
    week = pd.Timestamp(week_start_ms(DAY), unit="ms", tz="UTC")
    pos = int((ts - week) / pd.Timedelta(minutes=15))
    return float(sid + pos % 96)


def test_fallback_to_energy_charts_when_smard_fails(cfg: PlatformConfig) -> None:
    start, end = delivery_day_bounds_utc(DAY, DAY + dt.timedelta(days=1))
    hours = pd.date_range(start, end, freq="h", inclusive="left", tz="UTC")
    ec_price = {
        "unix_seconds": [int(t.timestamp()) for t in hours],
        "price": [float(i) for i in range(len(hours))],
        "unit": "EUR / MWh",
    }
    session = FakeSession(handler_factory({4169}, ec_price))
    clients = make_clients(cfg, session=session)
    result = build_dataset(cfg, DAY, DAY + dt.timedelta(days=1), keys=["price_da"], clients=clients)
    meta = result.metadata["hour"]["series"]["price_da"]
    assert meta["source"] == "energy_charts"
    assert "SourceUnavailableError" in meta["fallback_reason"]
    hour = result.frames["hour"]["price_da"]
    assert hour.tolist() == [float(i) for i in range(25)]
    # Hourly product before Oct 2025: the quarter-hour price equals the hourly price.
    qh = result.frames["quarterhour"]["price_da"]
    assert qh.iloc[:4].tolist() == [0.0] * 4


def test_series_without_fallback_fails_loudly(cfg: PlatformConfig) -> None:
    session = FakeSession(handler_factory({1226}))
    clients = make_clients(cfg, session=session)
    with pytest.raises(SourceUnavailableError):
        build_dataset(cfg, DAY, DAY + dt.timedelta(days=1), keys=["hydro"], clients=clients)


def test_optional_series_skipped_without_credentials(cfg: PlatformConfig) -> None:
    clients = make_clients(cfg, session=FakeSession(handler_factory(set())), credentials=None)
    clients.netztransparenz._credentials = None
    result = build_dataset(
        cfg, DAY, DAY + dt.timedelta(days=1), keys=["id_aep", "load"], clients=clients
    )
    assert "id_aep" in result.skipped
    assert list(result.frames["hour"].columns) == ["load"]


def test_series_outside_validity_is_skipped(cfg: PlatformConfig) -> None:
    clients = make_clients(cfg, session=FakeSession(handler_factory(set())))
    result = build_dataset(cfg, DAY, DAY + dt.timedelta(days=1), keys=["nuclear"], clients=clients)
    assert result.skipped == {"nuclear": "outside the series' validity window"}


def test_upsert_merges_new_values(cfg: PlatformConfig, tmp_path: Path) -> None:
    store = ParquetStore(tmp_path / "p")
    idx = pd.date_range("2024-01-01", periods=3, freq="h", tz="UTC", name="timestamp_utc")
    store.write(
        pd.DataFrame({"a": [1.0, 2.0, np.nan]}, index=idx),
        "hour",
        {"series": {"a": {"source": "x"}}},
    )
    store.upsert(
        pd.DataFrame({"a": [np.nan, 5.0, 6.0], "b": [1.0, 1.0, 1.0]}, index=idx),
        "hour",
        {"series": {"b": {"source": "y"}}},
    )
    out = store.read("hour")
    assert out["a"].tolist() == [1.0, 5.0, 6.0] and "b" in out
    assert (
        json.dumps(store.metadata("hour")["series"], sort_keys=True)
        == '{"a": {"source": "x"}, "b": {"source": "y"}}'
    )


def test_upsert_merges_frames_with_different_time_units(tmp_path: Path) -> None:
    """Regression: an index in seconds merged with one in microseconds became object dtype."""
    store = ParquetStore(tmp_path)
    idx = pd.date_range("2024-01-01", periods=4, freq="h", tz="UTC", name="timestamp_utc")
    store.write(pd.DataFrame({"a": [1.0, 2, 3, 4]}, index=idx.as_unit("us")), "hour", {})
    new = pd.DataFrame({"b": [9.0, 9]}, index=idx[2:].as_unit("s"))
    store.upsert(new, "hour", {})
    out = store.read("hour")
    assert isinstance(out.index, pd.DatetimeIndex) and str(out.index.tz) == "UTC"
    assert out["b"].notna().sum() == 2 and out["a"].notna().sum() == 4
