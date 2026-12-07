from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from powertrade.config import PlatformConfig
from powertrade.data.cache import RawCache
from powertrade.data.energy_charts_client import (
    EnergyChartsClient,
    month_windows,
    parse_response,
)
from powertrade.data.errors import CredentialsMissingError, SourceResponseError
from powertrade.data.fetcher import CachedFetcher
from powertrade.data.http import HttpClient
from powertrade.data.netztransparenz_client import (
    NetztransparenzClient,
    credentials_from_env,
    parse_csv,
)
from tests.conftest import FIXTURES, FakeSession, make_response

EC = FIXTURES / "energy_charts"


def test_parse_public_power_and_cbet() -> None:
    wind = parse_response(
        (EC / "public_power_de_2024-10-26T22.json").read_bytes(), "public_power", "Wind onshore"
    )
    assert len(wind) == 5
    assert wind.index[0] == pd.Timestamp("2024-10-26T22:00Z")
    assert wind.iloc[0] == pytest.approx(13211.3)
    net = parse_response((EC / "cbet_de_2024-10-26T22.json").read_bytes(), "cbet", "sum")
    assert net.iloc[0] == pytest.approx(-0.61)
    with pytest.raises(SourceResponseError, match="no 'Tidal'"):
        parse_response(
            (EC / "public_power_de_2024-10-26T22.json").read_bytes(), "public_power", "Tidal"
        )


def test_cbet_sign_matches_public_power_convention() -> None:
    """cbet 'sum' (GW) matches public_power 'Cross border electricity trading' (MW).

    In public_power, trading is stacked with generation, so a negative value is a
    net export; the same sign in cbet therefore means positive = net import.
    """
    trade_mw = parse_response(
        (EC / "public_power_de_2024-10-26T22.json").read_bytes(),
        "public_power",
        "Cross border electricity trading",
    )
    net_gw = parse_response((EC / "cbet_de_2024-10-26T22.json").read_bytes(), "cbet", "sum")
    assert (net_gw * 1000).tolist() == pytest.approx(trade_mw.tolist(), abs=1.0)


def test_month_windows() -> None:
    w = month_windows(pd.Timestamp("2024-01-15T00:00Z"), pd.Timestamp("2024-03-01T00:00Z"))
    assert [a.month for a, _ in w] == [1, 2]
    assert w[-1][1] == pd.Timestamp("2024-03-01T00:00Z")


def test_client_trims_and_caches(cfg: PlatformConfig, tmp_path: Path) -> None:
    body = (EC / "price_DE-LU_2024-10-26T22.json").read_bytes()

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> requests.Response:
        return make_response(200, body, url)

    session = FakeSession(handler)
    fetcher = CachedFetcher(RawCache(tmp_path), HttpClient(cfg.http, session=session), cfg.cache)
    client = EnergyChartsClient(fetcher, "https://api.energy-charts.info")
    start, end = pd.Timestamp("2024-10-26T23:00Z"), pd.Timestamp("2024-10-27T02:00Z")
    series, _prov, unit = client.fetch("price", "DE-LU", start, end)
    assert unit == "EUR/MWh" and len(series) == 3 and series.iloc[0] == 84.0
    assert session.calls[0][2]["params"]["bzn"] == "DE-LU"
    client.fetch("price", "DE-LU", start, end)
    assert len(session.calls) == 1  # month is final -> served from cache


def test_parse_ntp_documentation_example() -> None:
    s = parse_csv((FIXTURES / "netztransparenz" / "idaep_doc_example.csv").read_bytes())
    assert s.tolist() == [90.30, 46.35, 58.48]
    assert s.index[0] == pd.Timestamp("2023-07-01T00:00Z")


def test_parse_ntp_handles_local_time_zones_and_thousands() -> None:
    csv = (
        "Datum von;(Uhrzeit) von;Zeitzone;(Uhrzeit) bis;Zeitzone;ID AEP in €/MWh\n"
        "2024-01-01;01:00;CET;01:15;CET;1.234,50\n"
        "2024-07-01;02:00;CEST;02:15;CEST;\n"
    ).encode()
    s = parse_csv(csv)
    assert s.index[0] == pd.Timestamp("2024-01-01T00:00Z") and s.iloc[0] == 1234.5
    assert s.index[1] == pd.Timestamp("2024-07-01T00:00Z") and pd.isna(s.iloc[1])
    with pytest.raises(SourceResponseError, match="time zones"):
        parse_csv(b"a;b;c;d;e;f\n2024-01-01;00:00;PST;00:15;PST;1,0\n")


def test_ntp_credentials(cfg: PlatformConfig, tmp_path: Path) -> None:
    assert credentials_from_env({}) is None
    assert credentials_from_env({"NTP_CLIENT_ID": "a", "NTP_CLIENT_SECRET": "b"}) == ("a", "b")
    fetcher = CachedFetcher(
        RawCache(tmp_path),
        HttpClient(cfg.http, session=FakeSession(lambda m, u, k: make_response(500, ""))),
        cfg.cache,
    )
    client = NetztransparenzClient(fetcher, "https://ds", "https://id/token", None)
    with pytest.raises(CredentialsMissingError):
        client.fetch("IdAep", pd.Timestamp("2023-07-01T00:00Z"), pd.Timestamp("2023-07-02T00:00Z"))


def test_ntp_token_then_data(cfg: PlatformConfig, tmp_path: Path) -> None:
    csv = (FIXTURES / "netztransparenz" / "idaep_doc_example.csv").read_bytes()

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> requests.Response:
        if method == "POST":
            assert kwargs["data"]["grant_type"] == "client_credentials"
            return make_response(200, {"access_token": "tok", "expires_in": 3600}, url)
        assert kwargs["headers"]["Authorization"] == "Bearer tok"
        assert url.endswith("/IdAep/2023-07-01T00:00:00/2023-08-01T00:00:00")
        return make_response(200, csv, url)

    session = FakeSession(handler)
    fetcher = CachedFetcher(RawCache(tmp_path), HttpClient(cfg.http, session=session), cfg.cache)
    client = NetztransparenzClient(
        fetcher, "https://ds/api/v1/data", "https://id/token", ("id", "secret")
    )
    series, _prov = client.fetch(
        "IdAep", pd.Timestamp("2023-07-01T00:00Z"), pd.Timestamp("2023-07-02T00:00Z")
    )
    assert series.tolist() == [90.30, 46.35, 58.48]
    assert [c[0] for c in session.calls] == ["POST", "GET"]
    # Credentials never end up in the cache.
    for path in (tmp_path).rglob("*"):
        if path.is_file():
            assert b"secret" not in path.read_bytes()
