"""Cache-aware download policy shared by all source clients."""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from powertrade.config.models import CacheConfig
from powertrade.data.cache import CacheEntryMeta, RawCache, is_fresh
from powertrade.data.errors import CacheMissError, SourceUnavailableError
from powertrade.data.http import HttpClient

logger = logging.getLogger(__name__)


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass
class FetchStats:
    """Counters reported by the pipeline."""

    downloaded: int = 0
    from_cache: int = 0
    stale_used: int = 0
    keys: list[str] = field(default_factory=list)


class CachedFetcher:
    """Download through a :class:`RawCache`, or work strictly offline.

    Policy:

    * ``final`` entries (data that can no longer change) are served from the
      cache unless ``refresh`` is set.
    * Non-final entries are re-downloaded when older than ``max_age_hours``.
    * ``offline`` never touches the network and raises :class:`CacheMissError`
      if the entry is missing.
    * If a download fails and an older cached copy exists, the cached copy is
      used and counted as ``stale_used`` (it is still real, published data).
    """

    def __init__(
        self,
        cache: RawCache,
        http: HttpClient | None,
        policy: CacheConfig,
        *,
        offline: bool = False,
        refresh: bool = False,
        clock: Callable[[], dt.datetime] = utc_now,
    ) -> None:
        if not offline and http is None:
            raise ValueError("an HttpClient is required unless offline=True")
        self.cache = cache
        self.http = http
        self.policy = policy
        self.offline = offline
        self.refresh = refresh
        self.clock = clock
        self.stats = FetchStats()

    def fetch(
        self,
        key: str,
        url: str,
        *,
        final: bool,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | Callable[[], Mapping[str, str]] | None = None,
        allow_404: bool = False,
    ) -> tuple[bytes, CacheEntryMeta] | None:
        """Return payload bytes and provenance for ``key``.

        ``headers`` may be a callable, evaluated only when a download is needed
        (so an access token is requested only if the cache cannot serve).
        Returns ``None`` only when the source answered 404 and ``allow_404``.
        """
        cached = self.cache.get(key)
        now = self.clock()
        if (
            cached is not None
            and not self.refresh
            and (final or is_fresh(cached[1], now, self.policy.max_age_hours))
        ):
            self.stats.from_cache += 1
            return cached
        if self.offline:
            if cached is not None:
                self.stats.stale_used += 1
                logger.info("offline: using cached %s from %s", key, cached[1].fetched_at_utc)
                return cached
            raise CacheMissError(f"offline mode and {key} is not cached")
        assert self.http is not None
        try:
            hdrs = headers() if callable(headers) else headers
            resp = self.http.get(url, params=params, headers=hdrs, allow_404=allow_404)
        except SourceUnavailableError:
            if cached is not None:
                self.stats.stale_used += 1
                logger.warning(
                    "download of %s failed; using cached copy from %s",
                    key,
                    cached[1].fetched_at_utc,
                )
                return cached
            raise
        if resp is None:
            return None
        meta = self.cache.put(key, resp.content, resp.url, fetched_at=now)
        self.stats.downloaded += 1
        self.stats.keys.append(key)
        return resp.content, meta
