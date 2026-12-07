"""Energy-Charts API client (Fraunhofer ISE; data CC BY 4.0 unless stated).

Used for cross-border exchanges (not in SMARD's chart API) and as a fallback
for day-ahead prices and generation. Response shapes, verified 2026-12-07::

    /price?bzn=DE-LU&start=..&end=..
        -> {"unix_seconds": [...], "price": [...], "unit": "EUR / MWh"}
    /public_power?country=de&start=..&end=..
        -> {"unix_seconds": [...], "production_types": [{"name", "data"}, ...]}  MW
    /cbet|cbpf?country=de&start=..&end=..
        -> {"unix_seconds": [...], "countries": [{"name", "data"}, ...]}          GW

``unix_seconds`` are UTC interval starts. Cross-border values follow the
Energy-Charts convention in which a positive value is a net import into
Germany (consistent with ``Cross border electricity trading`` in
``public_power``, which is shown as negative when Germany exports).

Requests are split into calendar months so each month is cached once.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

import numpy as np
import pandas as pd

from powertrade.data.cache import CacheEntryMeta
from powertrade.data.errors import SourceResponseError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.smard_client import SeriesProvenance

logger = logging.getLogger(__name__)

#: Native unit of each endpoint's values.
ENDPOINT_UNITS: dict[str, str] = {
    "price": "EUR/MWh",
    "public_power": "MW",
    "cbet": "GW",
    "cbpf": "GW",
}

_LIST_FIELD = {"public_power": "production_types", "cbet": "countries", "cbpf": "countries"}


def month_windows(
    start: pd.Timestamp, end: pd.Timestamp
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Split ``[start, end)`` (UTC) into UTC calendar-month windows."""
    windows: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    cur = pd.Timestamp(year=start.year, month=start.month, day=1, tz="UTC")
    while cur < end:
        nxt = cur + pd.offsets.MonthBegin(1)
        windows.append((cur, nxt))
        cur = nxt
    return windows


class EnergyChartsClient:
    """Fetch Energy-Charts series month by month through the cached fetcher."""

    source_name = "energy_charts"

    def __init__(self, fetcher: CachedFetcher, base_url: str) -> None:
        self._fetcher = fetcher
        self._base = base_url.rstrip("/")

    def fetch(
        self, endpoint: str, key: str, start: pd.Timestamp, end: pd.Timestamp
    ) -> tuple[pd.Series, SeriesProvenance, str]:
        """Values of one named sub-series in ``[start, end)``.

        Args:
            endpoint: ``price``, ``public_power``, ``cbet`` or ``cbpf``.
            key: bidding zone for ``price`` (``DE-LU``); otherwise the name of
                the production type or country (e.g. ``"Wind onshore"``, ``"sum"``).

        Returns:
            (series, provenance, unit) with the endpoint's native unit.
        """
        if endpoint not in ENDPOINT_UNITS:
            raise ValueError(f"unsupported Energy-Charts endpoint {endpoint!r}")
        cutoff = self._fetcher.clock() - dt.timedelta(days=self._fetcher.policy.final_after_days)
        parts: list[pd.Series] = []
        metas: list[CacheEntryMeta] = []
        for m_start, m_end in month_windows(start, end):
            params = {
                "start": m_start.strftime("%Y-%m-%dT%H:%MZ"),
                "end": m_end.strftime("%Y-%m-%dT%H:%MZ"),
            }
            if endpoint == "price":
                params["bzn"] = key
                cache_scope = key
            else:
                params["country"] = "de"
                cache_scope = "de"
            got = self._fetcher.fetch(
                f"energy_charts/{endpoint}/{cache_scope}/{m_start:%Y-%m}.json",
                f"{self._base}/{endpoint}",
                params=params,
                final=m_end.to_pydatetime() < cutoff,
                allow_404=True,
            )
            if got is None:  # Energy-Charts answers 404 when a window has no data
                continue
            metas.append(got[1])
            parts.append(parse_response(got[0], endpoint, key))
        if parts:
            series = pd.concat(parts)
        else:
            series = pd.Series(
                [], dtype="float64", index=pd.DatetimeIndex([], tz="UTC", name="timestamp_utc")
            )
        # The API's end bound is inclusive; trim to the half-open window.
        series = series[(series.index >= start) & (series.index < end)]
        series = series[~series.index.duplicated(keep="last")]
        series.name = key
        prov = SeriesProvenance(
            source=self.source_name,
            detail=f"energy-charts {endpoint} key={key}",
            chunks=tuple(metas),
        )
        return series, prov, ENDPOINT_UNITS[endpoint]


def parse_response(content: bytes, endpoint: str, key: str) -> pd.Series:
    """Parse one Energy-Charts JSON payload into a UTC-indexed float series."""
    try:
        payload: dict[str, Any] = json.loads(content)
    except json.JSONDecodeError as exc:
        raise SourceResponseError(f"Energy-Charts {endpoint} is not valid JSON") from exc
    stamps = payload.get("unix_seconds")
    if not isinstance(stamps, list):
        raise SourceResponseError(f"Energy-Charts {endpoint} has no unix_seconds")
    if endpoint == "price":
        values = payload.get("price")
    else:
        items = payload.get(_LIST_FIELD[endpoint])
        if not isinstance(items, list):
            raise SourceResponseError(f"Energy-Charts {endpoint} has no {_LIST_FIELD[endpoint]}")
        match = [it for it in items if isinstance(it, dict) and it.get("name") == key]
        if not match:
            names = [it.get("name") for it in items if isinstance(it, dict)]
            raise SourceResponseError(f"Energy-Charts {endpoint} has no {key!r}; has {names}")
        values = match[0].get("data")
    if not isinstance(values, list) or len(values) != len(stamps):
        raise SourceResponseError(f"Energy-Charts {endpoint}/{key}: values do not match times")
    arr = np.array([np.nan if v is None else float(v) for v in values], dtype="float64")
    index = pd.DatetimeIndex(
        pd.to_datetime(np.asarray(stamps, dtype="int64"), unit="s", utc=True), name="timestamp_utc"
    )
    return pd.Series(arr, index=index, name=key)
