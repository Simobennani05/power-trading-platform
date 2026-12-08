import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

from powertrade.config import PlatformConfig
from powertrade.data.availability import (
    available_mask,
    day_ahead_decision_time,
    publication_times,
)
from powertrade.data.preprocessing import CleaningLog
from powertrade.data.timeutils import delivery_day_bounds_utc, utc_grid
from powertrade.data.validation import check_series, new_report


def test_day_ahead_prices_public_day_before_at_13(cfg: PlatformConfig) -> None:
    rule = cfg.availability_rules["day_ahead_auction"]
    idx = pd.DatetimeIndex(["2024-10-26T22:00Z", "2024-10-27T23:00Z"], tz="UTC")
    pub = publication_times(idx, rule)
    # delivery 2024-10-27 -> 2024-10-26 13:00 CEST = 11:00 UTC
    assert pub[0] == pd.Timestamp("2024-10-26T11:00Z")
    # delivery 2024-10-28 -> 2024-10-27 13:00 CET = 12:00 UTC
    assert pub[1] == pd.Timestamp("2024-10-27T12:00Z")


def test_decision_time_and_mask(cfg: PlatformConfig) -> None:
    decision = day_ahead_decision_time(dt.date(2024, 6, 12))
    assert decision == pd.Timestamp("2024-06-11T10:00Z")
    start, end = delivery_day_bounds_utc(dt.date(2024, 6, 10), dt.date(2024, 6, 13))
    idx = utc_grid(start, end, "hour")
    price = available_mask(idx, cfg.availability_rules["day_ahead_auction"], decision)
    local_day = pd.Series(idx.tz_convert("Europe/Berlin").date, index=idx)
    # Prices for D-2 and D-1 are known at the D-1 12:00 decision; D is not.
    assert price[local_day == dt.date(2024, 6, 11)].all()
    assert not price[local_day == dt.date(2024, 6, 12)].any()
    res = available_mask(idx, cfg.availability_rules["res_forecast_da"], decision)
    assert not res[local_day == dt.date(2024, 6, 12)].any()  # published 18:00, too late
    load = available_mask(idx, cfg.availability_rules["load_forecast_da"], decision)
    assert load[local_day == dt.date(2024, 6, 12)].all()
    actual = available_mask(idx, cfg.availability_rules["actual_conservative"], decision)
    assert actual[local_day == dt.date(2024, 6, 10)].all()
    assert not actual[local_day == dt.date(2024, 6, 11)].any()


def test_validation_flags_gaps_bounds_and_flatlines(cfg: PlatformConfig, tmp_path: Path) -> None:
    start, end = delivery_day_bounds_utc(dt.date(2024, 10, 26), dt.date(2024, 10, 29))
    idx = utc_grid(start, end, "hour")
    rng = np.random.default_rng(0)
    values = pd.Series(rng.normal(80, 20, len(idx)), index=idx)
    values.iloc[5:8] = np.nan
    values.iloc[10] = 6000.0
    q = check_series(
        "price_da",
        values,
        cfg.series["price_da"],
        cfg.market,
        60,
        "smard",
        log=CleaningLog(len(idx), 0, 0, 0, 0),
    )
    assert q.n_expected == 73  # 24 + 25 + 24 h across the October DST change
    assert q.longest_gap_hours == 3 and q.days_incomplete == 1
    assert q.n_above_max == 1 and q.status == "warning"

    flat = pd.Series(50.0, index=idx)
    qf = check_series("load", flat, cfg.series["load"], cfg.market, 60, "smard")
    assert qf.longest_flatline_hours == 73 and "flat line" in qf.issues[0]

    report = new_report("hour", start, end, [q, qf])
    json_path, csv_path = report.write(tmp_path)
    assert json.loads(json_path.read_text())["status"] == "warning"
    assert csv_path.exists()

    # A later build of one series (as with ``--series id_aep``) keeps the others.
    later_start, later_end = delivery_day_bounds_utc(dt.date(2024, 11, 1), dt.date(2024, 11, 2))
    ok = check_series(
        "load", flat.iloc[:24].add(np.arange(24.0)), cfg.series["load"], cfg.market, 60, "smard"
    )
    new_report("hour", later_start, later_end, [ok]).write(tmp_path)
    merged = pd.read_csv(csv_path).set_index("key")
    assert list(merged.index) == ["price_da", "load"]
    assert merged.loc["load", "status"] == "ok"  # replaced by the later check
    assert merged.loc["price_da", "status"] == "warning"  # kept from the first build
    assert merged.loc["load", "window_start_utc"] == str(later_start)
    assert json.loads(json_path.read_text())["status"] == "warning"


def test_solar_zero_nights_are_not_flatlines(cfg: PlatformConfig) -> None:
    start, end = delivery_day_bounds_utc(dt.date(2024, 12, 1), dt.date(2024, 12, 3))
    idx = utc_grid(start, end, "hour")
    hours = idx.tz_convert("Europe/Berlin").hour
    solar = pd.Series(np.where((hours > 8) & (hours < 16), 5000.0 + hours, 0.0), index=idx)
    q = check_series("solar", solar, cfg.series["solar"], cfg.market, 60, "smard")
    assert q.status == "ok"
