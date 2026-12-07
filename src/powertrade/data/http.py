"""Polite HTTP client: timeouts, bounded retries with backoff, request pacing."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import requests

from powertrade.config.models import HttpConfig
from powertrade.data.errors import SourceUnavailableError

logger = logging.getLogger(__name__)

RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


class SessionLike(Protocol):
    """The subset of :class:`requests.Session` used here (eases testing)."""

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response: ...


@dataclass(frozen=True)
class HttpResponse:
    """A successful response body with the final URL and status."""

    url: str
    status: int
    content: bytes


class HttpClient:
    """Small wrapper around ``requests`` with retries and pacing.

    Retries only on connection errors, timeouts and transient statuses
    (429 and 5xx), with exponential backoff, honouring ``Retry-After``.
    A 404 is returned to the caller (some sources use it for "no data").
    """

    def __init__(
        self,
        config: HttpConfig,
        *,
        session: SessionLike | None = None,
        min_interval_s: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cfg = config
        self._session: SessionLike = (
            session if session is not None else requests.Session()  # type: ignore[assignment]
        )
        self._min_interval = config.min_interval_s if min_interval_s is None else min_interval_s
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def _pace(self) -> None:
        if self._last_request is None:
            return
        wait = self._min_interval - (self._clock() - self._last_request)
        if wait > 0:
            self._sleep(wait)

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        allow_404: bool = False,
    ) -> HttpResponse | None:
        """Perform a request; return ``None`` for a 404 when ``allow_404``.

        Raises:
            SourceUnavailableError: after exhausting retries, or on a
                non-retryable HTTP error.
        """
        all_headers = {"User-Agent": self._cfg.user_agent, **(headers or {})}
        last_error: str = "no attempt made"
        for attempt in range(self._cfg.max_retries + 1):
            self._pace()
            self._last_request = self._clock()
            try:
                resp = self._session.request(
                    method,
                    url,
                    params=params,
                    data=data,
                    headers=all_headers,
                    timeout=self._cfg.timeout_s,
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                retry_after = None
            else:
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.ok:
                    return HttpResponse(
                        url=resp.url or url, status=resp.status_code, content=resp.content
                    )
                last_error = f"HTTP {resp.status_code}"
                if resp.status_code not in RETRY_STATUS:
                    raise SourceUnavailableError(f"{method} {url} failed: {last_error}")
                retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
            if attempt < self._cfg.max_retries:
                delay = (
                    retry_after
                    if retry_after is not None
                    else (self._cfg.backoff_base_s * 2**attempt)
                )
                logger.warning(
                    "%s %s: %s, retry %d/%d in %.1fs",
                    method,
                    url,
                    last_error,
                    attempt + 1,
                    self._cfg.max_retries,
                    delay,
                )
                self._sleep(delay)
        raise SourceUnavailableError(
            f"{method} {url} failed after {self._cfg.max_retries + 1} attempts: {last_error}"
        )

    def get(self, url: str, **kwargs: Any) -> HttpResponse | None:
        """GET shortcut, see :meth:`request`."""
        return self.request("GET", url, **kwargs)


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None
