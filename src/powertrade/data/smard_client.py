"""SMARD.de chart-data client (Bundesnetzagentur | SMARD.de, CC BY 4.0).

Endpoint contract, verified on 2026-12-07 for every series in the config::

    {base}/{id}/{region}/index_{resolution}.json
        -> {"timestamps": [epoch_ms, ...]}          weekly chunk starts
    {base}/{id}/{region}/{id}_{region}_{resolution}_{chunk_start_ms}.json
        -> {"meta_data": {...}, "series": [[epoch_ms, value | null], ...]}

``resolution`` is ``hour`` or ``quarterhour``. Chunks start at local Monday
00:00 (Europe/Berlin), so a chunk holds 167, 168 or 169 hours. Timestamps are
UTC epoch milliseconds of interval starts. ``null`` marks intervals without
data and is kept as NaN: nothing is filled or dropped here.

Volumes are served as MWh per interval; conversion to MW happens in
:mod:`powertrade.data.preprocessing`.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from powertrade.data.cache import CacheEntryMeta
from powertrade.data.errors import SourceResponseError
from powertrade.data.fetcher import CachedFetcher

logger = logging.getLogger(__name__)

_WEEK_MS = 7 * 24 * 3600 * 1000
#: Upper bound for the length of the last chunk (a 169 h week plus margin).
_LAST_CHUNK_SPAN_MS = _WEEK_MS + 2 * 3600 * 1000


@dataclass(frozen=True)
class SeriesProvenance:
    """Where the values of a fetched series came from."""

    source: str
    detail: str
    chunks: tuple[CacheEntryMeta, ...]


class SmardClient:
    """Fetch SMARD series through the shared cached fetcher."""

    source_name = "smard"

    def __init__(self, fetcher: CachedFetcher, base_url: str) -> None:
        self._fetcher = fetcher
        self._base = base_url.rstrip("/")

    # -- endpoints -----------------------------------------------------------------
    def _index_url(self, sid: int, region: str, resolution: str) -> str:
        return f"{self._base}/{sid}/{region}/index_{resolution}.json"

    def _chunk_url(self, sid: int, region: str, resolution: str, start_ms: int) -> str:
        return f"{self._base}/{sid}/{region}/{sid}_{region}_{resolution}_{start_ms}.json"

    @staticmethod
    def _key(sid: int, region: str, name: str) -> str:
        return f"smard/{sid}/{region}/{name}"

    def chunk_starts(self, sid: int, region: str, resolution: str) -> list[int]:
        """Weekly chunk start times (epoch ms), ascending."""
        got = self._fetcher.fetch(
            self._key(sid, region, f"index_{resolution}.json"),
            self._index_url(sid, region, resolution),
            final=False,
        )
        assert got is not None
        payload = _loads(got[0], "index")
        stamps = payload.get("timestamps")
        if not isinstance(stamps, list) or not all(isinstance(t, int) for t in stamps):
            raise SourceResponseError(f"SMARD index for {sid}/{region} has no timestamps list")
        return sorted(stamps)

    def fetch(
        self,
        sid: int,
        region: str,
        resolution: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> tuple[pd.Series, SeriesProvenance]:
        """Raw values in ``[start, end)`` with provenance.

        Args:
            sid: SMARD filter id, e.g. 4169.
            region: SMARD region code, e.g. ``"DE-LU"``.
            resolution: ``"hour"`` or ``"quarterhour"``.
            start, end: tz-aware UTC bounds.

        Returns:
            A float series indexed by UTC interval start (may contain NaN and,
            in principle, duplicate timestamps) and its provenance.
        """
        start_ms = int(start.value // 1_000_000)
        end_ms = int(end.value // 1_000_000)
        stamps = self.chunk_starts(sid, region, resolution)
        bounds = [*stamps[1:], (stamps[-1] + _LAST_CHUNK_SPAN_MS) if stamps else 0]
        needed = [
            (s, e) for s, e in zip(stamps, bounds, strict=True) if s < end_ms and e > start_ms
        ]
        final_cutoff_ms = int(
            (
                self._fetcher.clock() - dt.timedelta(days=self._fetcher.policy.final_after_days)
            ).timestamp()
            * 1000
        )
        rows: list[tuple[int, float]] = []
        metas: list[CacheEntryMeta] = []
        for chunk_start, chunk_end in needed:
            got = self._fetcher.fetch(
                self._key(sid, region, f"{resolution}_{chunk_start}.json"),
                self._chunk_url(sid, region, resolution, chunk_start),
                final=chunk_end < final_cutoff_ms,
            )
            assert got is not None
            metas.append(got[1])
            rows.extend(_parse_chunk(got[0], sid))
        if rows:
            ms = np.array([r[0] for r in rows], dtype="int64")
            vals = np.array([r[1] for r in rows], dtype="float64")
        else:
            ms = np.array([], dtype="int64")
            vals = np.array([], dtype="float64")
        index = pd.DatetimeIndex(pd.to_datetime(ms, unit="ms", utc=True), name="timestamp_utc")
        series = pd.Series(vals, index=index, name=str(sid))
        series = series[(series.index >= start) & (series.index < end)]
        prov = SeriesProvenance(
            source=self.source_name,
            detail=f"smard id={sid} region={region} resolution={resolution}",
            chunks=tuple(metas),
        )
        logger.debug(
            "SMARD %s/%s %s: %d values from %d chunks",
            sid,
            region,
            resolution,
            len(series),
            len(needed),
        )
        return series, prov


def _loads(content: bytes, what: str) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise SourceResponseError(f"SMARD {what} is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise SourceResponseError(f"SMARD {what} is not a JSON object")
    return payload


def _parse_chunk(content: bytes, sid: int) -> list[tuple[int, float]]:
    payload = _loads(content, f"chunk for {sid}")
    raw = payload.get("series")
    if not isinstance(raw, list):
        raise SourceResponseError(f"SMARD chunk for {sid} has no 'series' list")
    out: list[tuple[int, float]] = []
    for item in raw:
        if not (isinstance(item, list) and len(item) == 2 and isinstance(item[0], int)):
            raise SourceResponseError(f"SMARD chunk for {sid} has a malformed point: {item!r}")
        value = item[1]
        if value is None:
            out.append((item[0], float("nan")))
        elif isinstance(value, int | float):
            out.append((item[0], float(value)))
        else:
            raise SourceResponseError(f"SMARD chunk for {sid} has a non-numeric value {value!r}")
    return out
