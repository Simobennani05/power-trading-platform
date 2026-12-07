from pathlib import Path
from typing import Any

import pytest
import requests

from powertrade.config import PlatformConfig
from powertrade.data.cache import RawCache
from powertrade.data.errors import SourceUnavailableError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.http import HttpClient
from tests.conftest import FakeSession, make_response


def sequence_handler(responses: list[Any]) -> Any:
    it = iter(responses)

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> requests.Response:
        item = next(it)
        if isinstance(item, Exception):
            raise item
        return item

    return handler


def test_retries_transient_errors_then_succeeds(cfg: PlatformConfig) -> None:
    sleeps: list[float] = []
    session = FakeSession(
        sequence_handler(
            [
                requests.ConnectionError("boom"),
                make_response(503, "busy"),
                make_response(429, "slow down", headers={"Retry-After": "7"}),
                make_response(200, b"ok", "https://x"),
            ]
        )
    )
    client = HttpClient(cfg.http, session=session, sleep=sleeps.append)
    resp = client.get("https://x")
    assert resp is not None and resp.content == b"ok"
    assert len(session.calls) == 4
    assert sleeps[-1] == 7.0  # Retry-After honoured


def test_gives_up_after_max_retries(cfg: PlatformConfig) -> None:
    session = FakeSession(lambda m, u, k: make_response(500, "err"))
    client = HttpClient(cfg.http, session=session, sleep=lambda s: None)
    with pytest.raises(SourceUnavailableError, match="attempts"):
        client.get("https://x")
    assert len(session.calls) == cfg.http.max_retries + 1


def test_non_retryable_status_fails_fast_and_404_optional(cfg: PlatformConfig) -> None:
    session = FakeSession(lambda m, u, k: make_response(403, "no"))
    client = HttpClient(cfg.http, session=session, sleep=lambda s: None)
    with pytest.raises(SourceUnavailableError, match="403"):
        client.get("https://x")
    assert len(session.calls) == 1
    session404 = FakeSession(lambda m, u, k: make_response(404, "none"))
    assert HttpClient(cfg.http, session=session404).get("https://x", allow_404=True) is None


def test_pacing_waits_between_requests(cfg: PlatformConfig) -> None:
    now = [0.0]
    sleeps: list[float] = []
    session = FakeSession(lambda m, u, k: make_response(200, b"x"))
    client = HttpClient(
        cfg.http, session=session, min_interval_s=0.5, sleep=sleeps.append, clock=lambda: now[0]
    )
    client.get("https://x")
    now[0] = 0.1
    client.get("https://x")
    assert sleeps == [pytest.approx(0.4)]


def test_cache_roundtrip_and_checksum(tmp_path: Path) -> None:
    cache = RawCache(tmp_path)
    meta = cache.put("a/b.json", b"payload", "https://x")
    got = cache.get("a/b.json")
    assert got is not None and got[0] == b"payload" and got[1].sha256 == meta.sha256
    (tmp_path / "a" / "b.json").write_bytes(b"tampered")
    assert cache.get("a/b.json") is None
    with pytest.raises(ValueError):
        cache.put("../escape.json", b"x", "u")


def test_fetcher_uses_stale_cache_when_download_fails(cfg: PlatformConfig, tmp_path: Path) -> None:
    cache = RawCache(tmp_path)
    cache.put("k.json", b"old", "https://x")
    session = FakeSession(lambda m, u, k: make_response(500, "down"))
    fetcher = CachedFetcher(
        cache, HttpClient(cfg.http, session=session, sleep=lambda s: None), cfg.cache, refresh=True
    )
    got = fetcher.fetch("k.json", "https://x", final=False)
    assert got is not None and got[0] == b"old"
    assert fetcher.stats.stale_used == 1


def test_header_factory_only_called_on_download(cfg: PlatformConfig, tmp_path: Path) -> None:
    calls = []

    def headers() -> dict[str, str]:
        calls.append(1)
        return {"Authorization": "Bearer t"}

    session = FakeSession(lambda m, u, k: make_response(200, b"x"))
    fetcher = CachedFetcher(RawCache(tmp_path), HttpClient(cfg.http, session=session), cfg.cache)
    fetcher.fetch("k.json", "https://x", final=True, headers=headers)
    fetcher.fetch("k.json", "https://x", final=True, headers=headers)
    assert calls == [1]
    assert session.calls[0][2]["headers"]["Authorization"] == "Bearer t"
