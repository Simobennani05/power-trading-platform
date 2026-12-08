"""Feature tables: calendar, DST-safe lags and the look-ahead guard.

Inputs are controlled synthetic series built here (not market data): each
value encodes its own timestamp so a leaked value is detectable.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from powertrade.config import PlatformConfig
from powertrade.data.availability import publication_times
from powertrade.data.timeutils import delivery_day_bounds_utc
from powertrade.features import (
    FeatureTable,
    InformationLeakageError,
    assert_no_leakage,
    build_day_ahead_table,
    build_hours_ahead_table,
    calendar_features,
)
from powertrade.features.feature_engineering import FeatureSource

SERIES = (
    "price_da",
    "load_forecast",
    "residual_load",
    "wind_onshore_forecast",
    "wind_offshore_forecast",
    "solar_forecast",
)


def synthetic_hourly(start: str = "2024-09-01", end: str = "2024-12-01") -> pd.DataFrame:
    idx = pd.date_range(start, end, freq="h", tz="UTC", inclusive="left", name="timestamp_utc")
    rng = np.random.default_rng(1)
    base = idx.as_unit("ns").asi8 / 3.6e12  # hours since epoch: encodes the timestamp
    return pd.DataFrame(
        {s: base + i * 1e7 + rng.normal(0, 0.01, len(idx)) for i, s in enumerate(SERIES)},
        index=idx,
    )


def corrupt_after(
    hourly: pd.DataFrame, cfg: PlatformConfig, origin: pd.Timestamp, realtime: set[str]
) -> pd.DataFrame:
    """Overwrite every value that was not yet public at ``origin``."""
    out = hourly.copy()
    idx = pd.DatetimeIndex(hourly.index)
    for col in hourly:
        if col in realtime:
            late = idx > origin
        else:
            rule = cfg.availability_rules[cfg.series[col].availability]
            late = publication_times(idx, rule) > origin
        out.loc[np.asarray(late), col] = 1e12
    return out


def test_calendar_holidays_and_bridge_days() -> None:
    idx = pd.DatetimeIndex(
        ["2024-10-03T10:00Z", "2024-10-04T10:00Z", "2024-12-25T10:00Z", "2024-10-08T10:00Z"],
        tz="UTC",
    )
    cal = calendar_features(idx)
    assert cal["is_holiday"].tolist() == [1, 0, 1, 0]
    assert cal["is_bridge_day"].tolist() == [0, 1, 0, 0]  # Friday after German Unity Day
    assert cal["hour"].tolist() == [12, 12, 11, 12]  # local time


def test_day_ahead_table_passes_guard(cfg: PlatformConfig) -> None:
    table = build_day_ahead_table(synthetic_hourly(), cfg)
    assert len(table.X) > 0 and table.X.notna().all().all()
    origin_local = pd.DatetimeIndex(table.origin).tz_convert("Europe/Berlin")
    assert set(origin_local.hour) == {12} and set(origin_local.minute) == {0}


@pytest.mark.parametrize(
    "day", [dt.date(2024, 10, 27), dt.date(2024, 10, 28), dt.date(2024, 11, 15)]
)
def test_day_ahead_features_ignore_post_origin_data(cfg: PlatformConfig, day: dt.date) -> None:
    hourly = synthetic_hourly()
    clean = build_day_ahead_table(hourly, cfg)
    start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1))
    rows = (clean.X.index >= start) & (clean.X.index < end)
    origin = clean.origin[rows].iloc[0]
    corrupted = build_day_ahead_table(corrupt_after(hourly, cfg, origin, set()), cfg)
    pd.testing.assert_frame_equal(clean.X[rows], corrupted.X.loc[clean.X.index[rows]])


@pytest.mark.parametrize("horizon", [1, 24])
def test_hours_ahead_features_ignore_post_origin_data(cfg: PlatformConfig, horizon: int) -> None:
    hourly = synthetic_hourly()
    clean = build_hours_ahead_table(hourly, cfg, horizon)
    target = pd.Timestamp("2024-11-10T15:00Z")
    origin = clean.origin.loc[target]
    corrupted = build_hours_ahead_table(
        corrupt_after(hourly, cfg, origin, {"price_da"}), cfg, horizon
    )
    pd.testing.assert_series_equal(clean.X.loc[target], corrupted.X.loc[target])


def test_dst_days_take_lags_from_previous_local_day(cfg: PlatformConfig) -> None:
    hourly = synthetic_hourly()
    table = build_day_ahead_table(hourly, cfg)
    price = hourly["price_da"]
    for day, n_hours in ((dt.date(2024, 10, 27), 25), (dt.date(2024, 10, 28), 24)):
        start, end = delivery_day_bounds_utc(day, day + dt.timedelta(days=1))
        rows = table.X[(table.X.index >= start) & (table.X.index < end)]
        assert len(rows) == n_hours
        d1_start, d1_end = delivery_day_bounds_utc(day - dt.timedelta(days=1), day)
        d1 = price[(price.index >= d1_start) & (price.index < d1_end)]
        # Every lag-1 value comes from D-1, never from day D itself.
        assert rows["price_d1_same_hour"].between(d1.min() - 1, d1.max() + 1).all()


def test_hours_ahead_drops_unpublished_load_forecast(cfg: PlatformConfig) -> None:
    t1 = build_hours_ahead_table(synthetic_hourly(), cfg, 1)
    t24 = build_hours_ahead_table(synthetic_hourly(), cfg, 24)
    assert "load_forecast" in t1.X
    assert "load_forecast" not in t24.X
    assert any("load_forecast dropped" in n for n in t24.notes)


def test_guard_rejects_a_leaking_feature(cfg: PlatformConfig) -> None:
    table = build_day_ahead_table(synthetic_hourly(), cfg)
    table.X["price_same_hour_today"] = table.y.to_numpy()
    table.sources["price_same_hour_today"] = FeatureSource(
        "price_da", pd.Series(table.y.index, index=table.y.index)
    )
    with pytest.raises(InformationLeakageError, match="price_same_hour_today"):
        assert_no_leakage(table, cfg)


def test_res_forecasts_only_as_labelled_sensitivity(cfg: PlatformConfig) -> None:
    table = build_day_ahead_table(synthetic_hourly(), cfg, include_res_forecasts=True, task="sens")
    assert "residual_load_forecast" in table.X
    assert "solar_forecast" in table.assumed_available
    assert any("after gate closure" in n for n in table.notes)
    strict = FeatureTable(**{**table.__dict__, "assumed_available": frozenset()})
    with pytest.raises(InformationLeakageError):
        assert_no_leakage(strict, cfg)


def test_spring_gap_takes_lags_from_the_hour_after_the_gap(cfg: PlatformConfig) -> None:
    """The 23-hour day has no 02:00: lags for 02:00 use 03:00 of the same source day."""
    hourly = synthetic_hourly("2024-03-01", "2024-04-20")
    table = build_day_ahead_table(hourly, cfg)
    local = pd.DatetimeIndex(table.X.index).tz_convert("Europe/Berlin")
    days = pd.Series(local.date, index=table.X.index)
    # 2024-03-31 is the short day; its lags reach the following days.
    for day, n_hours in (
        (dt.date(2024, 3, 31), 23),
        (dt.date(2024, 4, 1), 24),
        (dt.date(2024, 4, 2), 24),
        (dt.date(2024, 4, 3), 24),
        (dt.date(2024, 4, 7), 24),
    ):
        assert int((days == day).sum()) == n_hours
    row = table.X[(days == dt.date(2024, 4, 1)).to_numpy() & (local.hour == 2)].iloc[0]
    src = pd.Timestamp("2024-03-31 03:00").tz_localize("Europe/Berlin").tz_convert("UTC")
    assert row["price_d1_same_hour"] == pytest.approx(hourly.loc[src, "price_da"])
