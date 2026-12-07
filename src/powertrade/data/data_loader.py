"""Build the processed market datasets from the configured sources.

For each configured series the builder fetches the full window from the
series' primary source. If that fails (source down, offline cache miss,
malformed payload), it fetches the **whole window** from the configured
fallback source instead, and records this in the provenance. Partial gaps are
never patched from a second source, so one column always has one source per
build window.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from powertrade.config.loader import config_fingerprint, resolve_path
from powertrade.config.models import PlatformConfig, SeriesConfig
from powertrade.data.cache import RawCache
from powertrade.data.energy_charts_client import EnergyChartsClient
from powertrade.data.errors import CredentialsMissingError, DataError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.http import HttpClient, SessionLike
from powertrade.data.netztransparenz_client import NetztransparenzClient, credentials_from_env
from powertrade.data.preprocessing import (
    CleaningLog,
    clean_series,
    market_regime,
    split_resolutions,
    to_mean_mw,
)
from powertrade.data.smard_client import SeriesProvenance, SmardClient
from powertrade.data.store import ParquetStore
from powertrade.data.timeutils import delivery_day_bounds_utc
from powertrade.data.validation import QualityReport, SeriesQuality, check_series, new_report

logger = logging.getLogger(__name__)

RESOLUTIONS = ("quarterhour", "hour")
_MINUTES = {"quarterhour": 15, "hour": 60}


@dataclass
class Clients:
    smard: SmardClient
    energy_charts: EnergyChartsClient
    netztransparenz: NetztransparenzClient
    fetchers: list[CachedFetcher]


def make_clients(
    cfg: PlatformConfig,
    *,
    offline: bool = False,
    refresh: bool = False,
    session: SessionLike | None = None,
    credentials: tuple[str, str] | None = None,
) -> Clients:
    """Create source clients sharing one raw cache."""
    cache = RawCache(resolve_path(cfg.storage.raw_dir))
    http = None if offline else HttpClient(cfg.http, session=session)
    ntp_http = (
        None
        if offline
        else HttpClient(
            cfg.http, session=session, min_interval_s=cfg.sources.netztransparenz.min_interval_s
        )
    )
    main = CachedFetcher(cache, http, cfg.cache, offline=offline, refresh=refresh)
    ntp = CachedFetcher(cache, ntp_http, cfg.cache, offline=offline, refresh=refresh)
    return Clients(
        smard=SmardClient(main, cfg.sources.smard.base_url),
        energy_charts=EnergyChartsClient(main, cfg.sources.energy_charts.base_url),
        netztransparenz=NetztransparenzClient(
            ntp,
            cfg.sources.netztransparenz.base_url,
            cfg.sources.netztransparenz.token_url,
            credentials if credentials is not None else credentials_from_env(),
        ),
        fetchers=[main, ntp],
    )


@dataclass
class SeriesResult:
    key: str
    quarterhour: pd.Series
    hour: pd.Series
    source: str
    provenance: SeriesProvenance | None
    log: CleaningLog | None
    fallback_reason: str | None = None


@dataclass
class BuildResult:
    """Outcome of one dataset build."""

    frames: dict[str, pd.DataFrame]
    reports: dict[str, QualityReport]
    metadata: dict[str, dict[str, Any]]
    skipped: dict[str, str] = field(default_factory=dict)


def _fetch_primary(
    clients: Clients, s: SeriesConfig, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[pd.Series, SeriesProvenance, str, bool]:
    """Return raw values, provenance, unit and whether hourly values may appear."""
    if s.source == "smard":
        assert s.smard_id is not None and s.region is not None
        raw, prov = clients.smard.fetch(s.smard_id, s.region, "quarterhour", start, end)
        unit = "EUR/MWh" if s.quantity == "price" else "MWh_per_interval"
        return raw, prov, unit, False
    if s.source == "energy_charts":
        assert s.endpoint is not None and s.key is not None
        raw, prov, unit = clients.energy_charts.fetch(s.endpoint, s.key, start, end)
        return raw, prov, unit, True
    assert s.endpoint is not None
    raw, prov = clients.netztransparenz.fetch(s.endpoint, start, end)
    return raw, prov, "EUR/MWh", False


def _fetch_fallback(
    clients: Clients, s: SeriesConfig, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[pd.Series, SeriesProvenance, str, bool]:
    assert s.fallback is not None
    raw, prov, unit = clients.energy_charts.fetch(s.fallback.endpoint, s.fallback.key, start, end)
    return raw, prov, unit, True


def build_series(
    clients: Clients, cfg: PlatformConfig, key: str, start: pd.Timestamp, end: pd.Timestamp
) -> SeriesResult:
    """Fetch, convert and clean one series to both resolutions."""
    s = cfg.series[key]
    fallback_reason: str | None = None
    try:
        raw, prov, unit, mixed = _fetch_primary(clients, s, start, end)
    except CredentialsMissingError:
        raise
    except DataError as exc:
        if s.fallback is None:
            raise
        fallback_reason = f"{type(exc).__name__}: {exc}"
        logger.warning(
            "%s: primary source failed (%s); using fallback %s/%s",
            key,
            fallback_reason,
            s.fallback.source,
            s.fallback.endpoint,
        )
        raw, prov, unit, mixed = _fetch_fallback(clients, s, start, end)

    # Volumes -> mean MW. SMARD serves MWh per 15-minute interval here;
    # Energy-Charts serves MW (public_power) or GW (cross-border).
    values = raw if s.quantity == "price" else to_mean_mw(raw, unit, 15)
    grid, log = clean_series(values, start, end, 15)
    regime = market_regime(
        pd.DatetimeIndex(grid.index), cfg.market.quarter_hour_mtu_start, cfg.market.timezone
    )
    quarter, hour = split_resolutions(
        grid, is_price=s.quantity == "price", regime=regime, allow_hourly_values=mixed
    )
    # Outside a series' validity window values are absent by definition.
    for bound, keep in ((s.start, "after"), (s.end, "before")):
        if bound is None:
            continue
        edge = delivery_day_bounds_utc(bound, bound + dt.timedelta(days=1), cfg.market.timezone)[0]
        if keep == "after":
            quarter, hour = quarter[quarter.index >= edge], hour[hour.index >= edge]
        else:
            quarter, hour = quarter[quarter.index < edge], hour[hour.index < edge]
    return SeriesResult(
        key=key,
        quarterhour=quarter.rename(key),
        hour=hour.rename(key),
        source=prov.source,
        provenance=prov,
        log=log,
        fallback_reason=fallback_reason,
    )


def build_dataset(
    cfg: PlatformConfig,
    start_day: dt.date,
    end_day: dt.date,
    *,
    keys: Iterable[str] | None = None,
    clients: Clients | None = None,
    offline: bool = False,
    refresh: bool = False,
) -> BuildResult:
    """Download, clean and validate the requested series for ``[start_day, end_day)``.

    Optional series (ID-AEP) are skipped with a note when credentials are
    missing; any other failure of a series without a working fallback aborts.
    """
    clients = clients or make_clients(cfg, offline=offline, refresh=refresh)
    start, end = delivery_day_bounds_utc(start_day, end_day, cfg.market.timezone)
    wanted = list(keys) if keys is not None else list(cfg.series)
    unknown = sorted(set(wanted) - set(cfg.series))
    if unknown:
        raise KeyError(f"unknown series: {unknown}")

    results: dict[str, SeriesResult] = {}
    skipped: dict[str, str] = {}
    for key in wanted:
        s = cfg.series[key]
        if (s.end is not None and s.end <= start_day) or (
            s.start is not None and s.start >= end_day
        ):
            skipped[key] = "outside the series' validity window"
            continue
        try:
            results[key] = build_series(clients, cfg, key, start, end)
        except CredentialsMissingError as exc:
            if not s.optional:
                raise
            skipped[key] = str(exc)
            logger.info("skipping %s: %s", key, exc)
        logger.info("%s done", key)

    frames: dict[str, pd.DataFrame] = {}
    reports: dict[str, QualityReport] = {}
    metadata: dict[str, dict[str, Any]] = {}
    fingerprint = config_fingerprint(cfg)
    for res in RESOLUTIONS:
        cols = {k: getattr(r, res) for k, r in results.items()}
        frame = (
            pd.DataFrame(cols)
            if cols
            else pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC", name="timestamp_utc"))
        )
        frame.index.name = "timestamp_utc"
        frames[res] = frame
        qualities: list[SeriesQuality] = [
            check_series(
                k,
                getattr(r, res),
                cfg.series[k],
                cfg.market,
                _MINUTES[res],
                r.source,
                log=r.log,
                tz=cfg.market.timezone,
            )
            for k, r in results.items()
        ]
        reports[res] = new_report(res, start, end, qualities)
        metadata[res] = {
            "config_fingerprint": fingerprint,
            "built_utc": dt.datetime.now(dt.UTC).isoformat(),
            "window_start_utc": str(start),
            "window_end_utc": str(end),
            "timezone": cfg.market.timezone,
            "quarter_hour_mtu_start": str(cfg.market.quarter_hour_mtu_start),
            "series": {
                k: {
                    "source": r.source,
                    "detail": r.provenance.detail if r.provenance else None,
                    "n_raw_files": len(r.provenance.chunks) if r.provenance else 0,
                    "fallback_reason": r.fallback_reason,
                    "nature": cfg.series[k].nature,
                    "quantity": cfg.series[k].quantity,
                    "unit": "EUR/MWh" if cfg.series[k].quantity == "price" else "MW",
                    "availability": cfg.series[k].availability,
                }
                for k, r in results.items()
            },
        }
    return BuildResult(frames=frames, reports=reports, metadata=metadata, skipped=skipped)


def save_build(cfg: PlatformConfig, result: BuildResult) -> dict[str, str]:
    """Upsert frames into the Parquet store and write quality reports."""
    store = ParquetStore(resolve_path(cfg.storage.processed_dir))
    report_dir = resolve_path(cfg.storage.reports_dir) / "data_quality"
    written: dict[str, str] = {}
    for res, frame in result.frames.items():
        if frame.shape[1] == 0:
            continue
        written[res] = str(store.upsert(frame, res, result.metadata[res]))
        result.reports[res].write(report_dir)
    return written


def load_market_data(
    cfg: PlatformConfig,
    resolution: str = "hour",
    columns: list[str] | None = None,
    *,
    with_regime: bool = True,
) -> pd.DataFrame:
    """Load a processed dataset, adding the day-ahead MTU regime label."""
    store = ParquetStore(resolve_path(cfg.storage.processed_dir))
    frame = store.read(resolution, columns=columns)
    if with_regime:
        frame["da_mtu_regime"] = market_regime(
            pd.DatetimeIndex(frame.index), cfg.market.quarter_hour_mtu_start, cfg.market.timezone
        )
    return frame
