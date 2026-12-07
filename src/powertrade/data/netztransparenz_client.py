"""Netztransparenz.de Web API client (German TSOs) for the ID-AEP index.

The ID-AEP (Index-Ausgleichsenergiepreis) is a 15-minute, volume-weighted
price index of continuous intraday trades, published by the four German TSOs
for imbalance pricing. It is the closest free, public proxy for German
intraday prices; it is an index, not a price at which a given order is
guaranteed to fill.

Access needs a free API client (OAuth2 client-credentials). Credentials are
read from the environment variables ``NTP_CLIENT_ID`` and
``NTP_CLIENT_SECRET`` (for example from a git-ignored ``.env`` file) and are
never written to disk or logs.

Endpoint (documentation v1.21)::

    GET {base}/IdAep/{yyyy-MM-ddTHH:mm:ss}/{yyyy-MM-ddTHH:mm:ss}     (UTC bounds)
    -> CSV, ';'-separated, decimal comma, optional UTF-8 BOM:
       Datum von;(Uhrzeit) von;Zeitzone;(Uhrzeit) bis;Zeitzone;ID AEP in €/MWh

Documented rate limit: 2 requests per second per IP.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import os
import time
from collections.abc import Mapping

import pandas as pd

from powertrade.data.cache import CacheEntryMeta
from powertrade.data.energy_charts_client import month_windows
from powertrade.data.errors import CredentialsMissingError, SourceResponseError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.http import HttpClient
from powertrade.data.smard_client import SeriesProvenance

logger = logging.getLogger(__name__)

ENV_CLIENT_ID = "NTP_CLIENT_ID"
ENV_CLIENT_SECRET = "NTP_CLIENT_SECRET"

_TZ_OFFSETS_H = {"UTC": 0, "CET": 1, "MEZ": 1, "CEST": 2, "MESZ": 2}


def credentials_from_env(env: Mapping[str, str] | None = None) -> tuple[str, str] | None:
    """Return ``(client_id, client_secret)`` from the environment, if both are set."""
    source = os.environ if env is None else env
    cid = source.get(ENV_CLIENT_ID, "").strip()
    secret = source.get(ENV_CLIENT_SECRET, "").strip()
    return (cid, secret) if cid and secret else None


class NetztransparenzClient:
    """Fetch ID-AEP month by month; requests a token only when downloading."""

    source_name = "netztransparenz"

    def __init__(
        self,
        fetcher: CachedFetcher,
        base_url: str,
        token_url: str,
        credentials: tuple[str, str] | None,
        token_http: HttpClient | None = None,
    ) -> None:
        self._fetcher = fetcher
        self._base = base_url.rstrip("/")
        self._token_url = token_url
        self._credentials = credentials
        self._token_http = token_http
        self._token: str | None = None
        self._token_expiry: float = 0.0

    def _auth_headers(self) -> dict[str, str]:
        if self._credentials is None:
            raise CredentialsMissingError(
                f"Netztransparenz needs {ENV_CLIENT_ID} and {ENV_CLIENT_SECRET} (see .env.example)"
            )
        if self._token is None or time.monotonic() >= self._token_expiry:
            http = self._token_http or self._fetcher.http
            if http is None:
                raise CredentialsMissingError("no HTTP client available to request a token")
            cid, secret = self._credentials
            resp = http.request(
                "POST",
                self._token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": cid,
                    "client_secret": secret,
                },
            )
            assert resp is not None
            try:
                body = json.loads(resp.content)
                self._token = str(body["access_token"])
                lifetime = float(body.get("expires_in", 3600))
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise SourceResponseError("Netztransparenz token response is malformed") from exc
            self._token_expiry = time.monotonic() + max(60.0, lifetime - 60.0)
        return {"Authorization": f"Bearer {self._token}", "Accept": "text/csv"}

    def fetch(
        self, endpoint: str, start: pd.Timestamp, end: pd.Timestamp
    ) -> tuple[pd.Series, SeriesProvenance]:
        """Values of ``endpoint`` (e.g. ``IdAep``) in ``[start, end)``, UTC-indexed."""
        cutoff = self._fetcher.clock() - dt.timedelta(days=self._fetcher.policy.final_after_days)
        parts: list[pd.Series] = []
        metas: list[CacheEntryMeta] = []
        for m_start, m_end in month_windows(start, end):
            url = f"{self._base}/{endpoint}/{m_start:%Y-%m-%dT%H:%M:%S}/{m_end:%Y-%m-%dT%H:%M:%S}"
            got = self._fetcher.fetch(
                f"netztransparenz/{endpoint}/{m_start:%Y-%m}.csv",
                url,
                final=m_end.to_pydatetime() < cutoff,
                headers=self._auth_headers,
                allow_404=True,
            )
            if got is None:
                continue
            metas.append(got[1])
            parts.append(parse_csv(got[0]))
        if parts:
            series = pd.concat(parts)
        else:
            series = pd.Series(
                [], dtype="float64", index=pd.DatetimeIndex([], tz="UTC", name="timestamp_utc")
            )
        series = series[(series.index >= start) & (series.index < end)]
        series.name = endpoint
        prov = SeriesProvenance(
            source=self.source_name, detail=f"netztransparenz {endpoint}", chunks=tuple(metas)
        )
        return series, prov


def parse_csv(content: bytes) -> pd.Series:
    """Parse a Netztransparenz format-13 CSV (date; from; tz; to; tz; value)."""
    text = content.decode("utf-8-sig").strip()
    if not text:
        return pd.Series(
            [], dtype="float64", index=pd.DatetimeIndex([], tz="UTC", name="timestamp_utc")
        )
    frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str, keep_default_na=False)
    if frame.shape[1] < 6:
        raise SourceResponseError(f"Netztransparenz CSV has {frame.shape[1]} columns, expected 6")
    date, start_time, tz = frame.iloc[:, 0], frame.iloc[:, 1], frame.iloc[:, 2].str.strip()
    unknown = sorted(set(tz) - set(_TZ_OFFSETS_H))
    if unknown:
        raise SourceResponseError(f"Netztransparenz CSV has unknown time zones {unknown}")
    local = pd.to_datetime(date + " " + start_time, format="%Y-%m-%d %H:%M")
    offsets = pd.to_timedelta(tz.map(_TZ_OFFSETS_H).astype(int), unit="h")
    utc = pd.DatetimeIndex((local - offsets).dt.tz_localize("UTC"), name="timestamp_utc")
    raw = frame.iloc[:, 5].str.strip()
    # Decimal comma (documented): drop thousands dots, then comma -> dot.
    has_comma = raw.str.contains(",", regex=False)
    raw = raw.where(
        ~has_comma, raw.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    )
    missing = raw.isin(["", "N.A.", "n.a."])
    values = pd.Series(pd.to_numeric(raw.where(~missing, "nan"), errors="coerce"))
    bad = values.isna() & ~missing
    if bad.any():
        raise SourceResponseError(
            f"Netztransparenz CSV has non-numeric values: {raw[bad].head(3).tolist()}"
        )
    return pd.Series(values.to_numpy(dtype="float64"), index=utc, name="IdAep")
