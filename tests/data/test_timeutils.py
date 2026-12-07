import datetime as dt

import pandas as pd
import pytest

from powertrade.data.timeutils import (
    delivery_day_bounds_utc,
    expected_intervals_per_day,
    local_calendar,
    to_utc_timestamp,
    utc_grid,
)


@pytest.mark.parametrize(
    ("day", "hours"),
    [
        (dt.date(2024, 3, 31), 23),
        (dt.date(2024, 10, 27), 25),
        (dt.date(2024, 6, 1), 24),
        (dt.date(2025, 3, 30), 23),
        (dt.date(2025, 10, 26), 25),
    ],
)
def test_delivery_day_lengths(day: dt.date, hours: int) -> None:
    assert expected_intervals_per_day(day, "hour") == hours
    assert expected_intervals_per_day(day, "quarterhour") == hours * 4


def test_bounds_are_local_midnights() -> None:
    start, end = delivery_day_bounds_utc(dt.date(2024, 10, 27), dt.date(2024, 10, 28))
    assert start == pd.Timestamp("2024-10-26T22:00Z")
    assert end == pd.Timestamp("2024-10-27T23:00Z")
    assert len(utc_grid(start, end, "hour")) == 25


def test_local_calendar_keeps_repeated_hour_distinct() -> None:
    start, end = delivery_day_bounds_utc(dt.date(2024, 10, 27), dt.date(2024, 10, 28))
    cal = local_calendar(utc_grid(start, end, "hour"))
    assert cal["mtu_of_day"].tolist() == list(range(25))
    two_am = cal[cal["timestamp_local"].dt.hour == 2]
    assert len(two_am) == 2
    assert sorted(two_am["utc_offset_h"].tolist()) == [1.0, 2.0]


def test_naive_timestamps_are_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        to_utc_timestamp("2024-01-01 00:00")
    assert to_utc_timestamp("2024-01-01T01:00+01:00") == pd.Timestamp("2024-01-01T00:00Z")


def test_bounds_require_order() -> None:
    with pytest.raises(ValueError):
        delivery_day_bounds_utc(dt.date(2024, 1, 2), dt.date(2024, 1, 1))
