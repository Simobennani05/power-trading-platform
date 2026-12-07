import datetime as dt
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from powertrade.config import PlatformConfig
from powertrade.data.cache import RawCache
from powertrade.data.errors import CacheMissError, SourceResponseError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.http import HttpClient
from powertrade.data.smard_client import SmardClient
from tests.conftest import FIXTURES, FakeSession, make_response

BASE = "https://www.smard.de/app/chart_data"
OCT_WEEK = 1729461600000  # Mon 2024-10-21 00:00 Europe/Berlin
MAR_WEEK = 1742770800000  # Mon 2025-03-24 00:00 Europe/Berlin
NEXT_AFTER_OCT = OCT_WEEK + 169 * 3600 * 1000


def smard_handler(index: list[int], chunks: dict[str, bytes]) -> Any:
    def handler(method: str, url: str, kwargs: dict[str, Any]) -> requests.Response:
        name = url.rsplit("/", 1)[-1]
        if name.startswith("index_"):
            return make_response(200, {"timestamps": index}, url)
        if name in chunks:
            return make_response(200, chunks[name], url)
        return make_response(404, "not found", url)

    return handler


def fixture_chunks() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (FIXTURES / "smard").glob("*.json")}


def make_client(
    cfg: PlatformConfig, tmp_path: Path, session: FakeSession | None, offline: bool = False
) -> SmardClient:
    http = None if offline else HttpClient(cfg.http, session=session)
    fetcher = CachedFetcher(RawCache(tmp_path / "raw"), http, cfg.cache, offline=offline)
    return SmardClient(fetcher, BASE)


def test_fetch_dst_week_has_169_hours(cfg: PlatformConfig, tmp_path: Path) -> None:
    session = FakeSession(smard_handler([OCT_WEEK, NEXT_AFTER_OCT], fixture_chunks()))
    client = make_client(cfg, tmp_path, session)
    start = pd.Timestamp(OCT_WEEK, unit="ms", tz="UTC")
    end = pd.Timestamp(NEXT_AFTER_OCT, unit="ms", tz="UTC")
    values, prov = client.fetch(4169, "DE-LU", "hour", start, end)
    assert len(values) == 169
    assert values.index.is_monotonic_increasing and values.index.is_unique
    local_days = pd.Series(values.index.tz_convert("Europe/Berlin").date).value_counts()
    assert local_days[dt.date(2024, 10, 27)] == 25
    assert values.iloc[0] == pytest.approx(-0.1)
    assert prov.source == "smard" and len(prov.chunks) == 1


def test_spring_dst_week_has_167_hours(cfg: PlatformConfig, tmp_path: Path) -> None:
    nxt = MAR_WEEK + 167 * 3600 * 1000
    session = FakeSession(smard_handler([MAR_WEEK, nxt], fixture_chunks()))
    client = make_client(cfg, tmp_path, session)
    values, _ = client.fetch(
        4169,
        "DE-LU",
        "hour",
        pd.Timestamp(MAR_WEEK, unit="ms", tz="UTC"),
        pd.Timestamp(nxt, unit="ms", tz="UTC"),
    )
    assert len(values) == 167
    # 2025-03-30 (23 h day) contains negative prices in this real week.
    assert (values < 0).sum() > 0


def test_window_is_half_open_and_trimmed(cfg: PlatformConfig, tmp_path: Path) -> None:
    session = FakeSession(smard_handler([OCT_WEEK, NEXT_AFTER_OCT], fixture_chunks()))
    client = make_client(cfg, tmp_path, session)
    start = pd.Timestamp("2024-10-26T22:00Z")  # local 2024-10-27 00:00
    end = pd.Timestamp("2024-10-27T23:00Z")  # local 2024-10-28 00:00
    values, _ = client.fetch(4169, "DE-LU", "hour", start, end)
    assert len(values) == 25
    assert values.index[0] == start and values.index[-1] < end


def test_cache_serves_second_request_and_offline(cfg: PlatformConfig, tmp_path: Path) -> None:
    session = FakeSession(smard_handler([OCT_WEEK, NEXT_AFTER_OCT], fixture_chunks()))
    client = make_client(cfg, tmp_path, session)
    start = pd.Timestamp(OCT_WEEK, unit="ms", tz="UTC")
    end = start + pd.Timedelta(days=7)
    first, _ = client.fetch(410, "DE", "hour", start, end)
    n_calls = len(session.calls)
    second, _ = client.fetch(410, "DE", "hour", start, end)
    assert len(session.calls) == n_calls  # index fresh, chunk final -> no new requests
    pd.testing.assert_series_equal(first, second)

    offline = make_client(cfg, tmp_path, None, offline=True)
    third, _ = offline.fetch(410, "DE", "hour", start, end)
    pd.testing.assert_series_equal(first, third)


def test_offline_without_cache_raises(cfg: PlatformConfig, tmp_path: Path) -> None:
    client = make_client(cfg, tmp_path, None, offline=True)
    with pytest.raises(CacheMissError):
        client.fetch(
            4169,
            "DE-LU",
            "hour",
            pd.Timestamp("2024-01-01T00:00Z"),
            pd.Timestamp("2024-01-02T00:00Z"),
        )


def test_nulls_become_nan_and_malformed_raises(cfg: PlatformConfig, tmp_path: Path) -> None:
    chunk = {"meta_data": {}, "series": [[OCT_WEEK, 1.5], [OCT_WEEK + 3600000, None]]}
    session = FakeSession(
        smard_handler(
            [OCT_WEEK],
            {
                f"1_DE_hour_{OCT_WEEK}.json": json.dumps(chunk).encode(),
                f"2_DE_hour_{OCT_WEEK}.json": b'{"series": [[1, "x"]]}',
            },
        )
    )
    client = make_client(cfg, tmp_path, session)
    start = pd.Timestamp(OCT_WEEK, unit="ms", tz="UTC")
    values, _ = client.fetch(1, "DE", "hour", start, start + pd.Timedelta(hours=2))
    assert values.iloc[0] == 1.5 and pd.isna(values.iloc[1])
    with pytest.raises(SourceResponseError):
        client.fetch(2, "DE", "hour", start, start + pd.Timedelta(hours=2))


def test_smard_and_energy_charts_prices_agree() -> None:
    """The same real auction result appears identically in both sources."""
    smard = json.loads((FIXTURES / "smard" / f"4169_DE-LU_hour_{OCT_WEEK}.json").read_text())
    smard_map = {ts: v for ts, v in smard["series"]}
    ec = json.loads((FIXTURES / "energy_charts" / "price_DE-LU_2024-10-26T22.json").read_text())
    for sec, price in zip(ec["unix_seconds"], ec["price"], strict=True):
        assert smard_map[sec * 1000] == pytest.approx(price)
