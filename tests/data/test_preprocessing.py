import datetime as dt

import numpy as np
import pandas as pd
import pytest

from powertrade.data.errors import SourceResponseError
from powertrade.data.preprocessing import (
    HOURLY_MTU,
    QUARTER_HOUR_MTU,
    aggregate_to_hourly,
    clean_series,
    expand_hourly_to_quarter_hours,
    market_regime,
    native_minutes,
    split_resolutions,
    to_mean_mw,
)
from powertrade.data.timeutils import delivery_day_bounds_utc, utc_grid

QH_START = dt.date(2025, 10, 1)


def qh_index(start: str, periods: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=periods, freq="15min", tz="UTC", name="timestamp_utc")


def test_to_mean_mw_units() -> None:
    s = pd.Series([250.0, 1000.0])
    assert to_mean_mw(s, "MWh_per_interval", 15).tolist() == [1000.0, 4000.0]
    assert to_mean_mw(s, "MWh_per_interval", 60).tolist() == [250.0, 1000.0]
    assert to_mean_mw(s, "GW", 15).tolist() == [250000.0, 1000000.0]
    with pytest.raises(ValueError):
        to_mean_mw(s, "kWh", 15)


def test_clean_reindexes_without_filling_and_dedups() -> None:
    idx = qh_index("2024-01-01T00:00Z", 4)
    raw = pd.Series([1.0, 2.0, 3.0, 9.0], index=idx[[0, 1, 1, 3]])
    out, log = clean_series(raw, idx[0], idx[0] + pd.Timedelta(hours=1), 15)
    assert len(out) == 4
    assert out.iloc[1] == 3.0  # last duplicate wins
    assert np.isnan(out.iloc[2])  # gap is not filled
    assert log.n_duplicates == 1 and log.n_conflicting_duplicates == 1


def test_clean_rejects_off_grid_timestamps() -> None:
    idx = pd.DatetimeIndex(["2024-01-01T00:07Z"], tz="UTC")
    with pytest.raises(SourceResponseError, match="grid"):
        clean_series(
            pd.Series([1.0], index=idx),
            pd.Timestamp("2024-01-01T00:00Z"),
            pd.Timestamp("2024-01-01T01:00Z"),
            15,
        )


def test_aggregate_requires_complete_hours() -> None:
    idx = qh_index("2024-01-01T00:00Z", 8)
    s = pd.Series([1, 2, 3, 4, 5, np.nan, 7, 8], index=idx, dtype=float)
    hourly = aggregate_to_hourly(s)
    assert hourly.iloc[0] == 2.5 and np.isnan(hourly.iloc[1])


def test_expand_hourly_price() -> None:
    idx = pd.date_range("2024-01-01T00:00Z", periods=2, freq="h", tz="UTC")
    out = expand_hourly_to_quarter_hours(pd.Series([10.0, 20.0], index=idx))
    assert out.tolist() == [10.0] * 4 + [20.0] * 4


def test_market_regime_switches_on_local_delivery_day() -> None:
    # Local 2025-10-01 00:00 CEST = 2025-09-30 22:00 UTC
    idx = pd.DatetimeIndex(["2025-09-30T21:45Z", "2025-09-30T22:00Z"], tz="UTC")
    assert market_regime(idx, QH_START).tolist() == [HOURLY_MTU, QUARTER_HOUR_MTU]


def test_split_pure_quarter_hour_source_treats_lone_value_as_gap() -> None:
    idx = qh_index("2024-01-01T00:00Z", 8)
    s = pd.Series([1, 2, 3, 4, 5, np.nan, np.nan, np.nan], index=idx, dtype=float)
    q, h = split_resolutions(
        s, is_price=False, regime=market_regime(idx, QH_START), allow_hourly_values=False
    )
    assert h.tolist()[0] == 2.5 and np.isnan(h.iloc[1])
    assert q.iloc[4] == 5.0  # quarter-hour value kept as is


def test_split_mixed_source_hourly_values() -> None:
    idx = qh_index("2024-01-01T00:00Z", 8)
    s = pd.Series([1, 2, 3, 4, 50, np.nan, np.nan, np.nan], index=idx, dtype=float)
    regime = market_regime(idx, QH_START)
    q, h = split_resolutions(s, is_price=False, regime=regime, allow_hourly_values=True)
    assert h.tolist() == [2.5, 50.0]
    assert q.iloc[4:].isna().all()  # a 15-minute value cannot be recovered from an hourly mean
    qp, hp = split_resolutions(s, is_price=True, regime=regime, allow_hourly_values=True)
    assert qp.iloc[4:].tolist() == [50.0] * 4  # hourly product price repeats per quarter-hour
    assert hp.tolist() == [2.5, 50.0]


def test_split_does_not_expand_prices_in_quarter_hour_regime() -> None:
    idx = qh_index("2025-10-01T00:00Z", 4)
    s = pd.Series([80.0, np.nan, np.nan, np.nan], index=idx)
    q, h = split_resolutions(
        s, is_price=True, regime=market_regime(idx, QH_START), allow_hourly_values=True
    )
    assert q.isna().all() and h.iloc[0] == 80.0


def test_native_minutes() -> None:
    assert native_minutes(qh_index("2024-01-01T00:00Z", 5)) == 15
    assert native_minutes(pd.DatetimeIndex([], tz="UTC")) is None


def test_grid_on_dst_days() -> None:
    start, end = delivery_day_bounds_utc(dt.date(2025, 3, 30), dt.date(2025, 3, 31))
    assert len(utc_grid(start, end, "quarterhour")) == 92
