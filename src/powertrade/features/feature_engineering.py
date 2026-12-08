"""Forecast feature tables with an explicit information-set (look-ahead) guard.

Every feature column records which data series it was computed from and, for
each row, the timestamp of the **latest** value of that series it used. The
guard converts these timestamps into publication instants (from the
availability rules in ``config/default.yaml``) and verifies that each is at
or before the row's forecast origin. A table that fails the guard is never
returned.

Two task families:

* ``day_ahead``: the tradeable task. Origin is day-ahead gate closure,
  D-1 12:00 Europe/Berlin; targets are all hourly prices of delivery day D.
  Lags are taken by **local delivery day and local hour**, so 23 h and 25 h
  days never pull a value from inside day D.
* ``hours_ahead``: statistical studies (1 h, 24 h ahead, rolling origin).
  The price series is treated as observed in real time: a price is "known"
  from the start of its interval. This is stated in every report because it
  is more information than a day-ahead trader has.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from powertrade.config.models import PlatformConfig
from powertrade.data.availability import day_ahead_decision_time, publication_times
from powertrade.data.timeutils import spring_gap_hours
from powertrade.features.calendar import calendar_features

logger = logging.getLogger(__name__)

PRICE = "price_da"


class InformationLeakageError(RuntimeError):
    """A feature uses information published after its forecast origin."""


@dataclass(frozen=True)
class FeatureSource:
    """Origin of one feature column: the series and the latest timestamp used per row."""

    series: str | None  # None for calendar features
    latest_ts: pd.Series | None  # UTC timestamps aligned with the table rows


@dataclass
class FeatureTable:
    """Design matrix, target and metadata of one forecast task."""

    task: str
    X: pd.DataFrame
    y: pd.Series
    origin: pd.Series
    reference: pd.Series  # last known value of the same hour (naive reference)
    sources: dict[str, FeatureSource]
    realtime_series: frozenset[str] = frozenset()
    assumed_available: frozenset[str] = frozenset()
    notes: list[str] = field(default_factory=list)

    def subset(self, mask: pd.Series | np.ndarray) -> FeatureTable:
        m = np.asarray(mask, dtype=bool)
        return FeatureTable(
            task=self.task,
            X=self.X[m],
            y=self.y[m],
            origin=self.origin[m],
            reference=self.reference[m],
            sources={
                k: FeatureSource(s.series, None if s.latest_ts is None else s.latest_ts[m])
                for k, s in self.sources.items()
            },
            realtime_series=self.realtime_series,
            assumed_available=self.assumed_available,
            notes=list(self.notes),
        )


# ----------------------------------------------------------------------------- guard
def leakage_violations(table: FeatureTable, cfg: PlatformConfig) -> dict[str, int]:
    """Count rows per column whose inputs were published after the origin."""
    out: dict[str, int] = {}
    origin = pd.DatetimeIndex(table.origin)
    for col, src in table.sources.items():
        if src.series is None or src.latest_ts is None:
            continue
        latest = pd.DatetimeIndex(src.latest_ts)
        valid = np.asarray(~np.asarray(latest.isna()))
        if src.series in table.realtime_series:
            published = latest
        else:
            rule = cfg.availability_rules[cfg.series[src.series].availability]
            arr = np.full(len(latest), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
            if valid.any():
                pub = publication_times(latest[valid], rule, cfg.market.timezone)
                arr[np.asarray(valid)] = (
                    pub.tz_convert("UTC").tz_localize(None).as_unit("ns").to_numpy()
                )
            published = pd.DatetimeIndex(arr).tz_localize("UTC")
        late = np.asarray(valid) & np.asarray(published > origin)
        if late.any():
            out[col] = int(late.sum())
    return out


def assert_no_leakage(table: FeatureTable, cfg: PlatformConfig) -> None:
    """Raise :class:`InformationLeakageError` unless every input was public at origin.

    Columns listed in ``table.assumed_available`` (explicit sensitivity runs)
    are exempt and reported in ``table.notes``.
    """
    bad = {
        c: n for c, n in leakage_violations(table, cfg).items() if c not in table.assumed_available
    }
    if bad:
        raise InformationLeakageError(f"{table.task}: features use future information: {bad}")


# ----------------------------------------------------------------------- helpers
def _local_day_and_hour(index: pd.DatetimeIndex, tz: str) -> tuple[pd.Index, np.ndarray]:
    local = index.tz_convert(tz)
    return pd.Index(local.date), np.asarray(local.hour)


def _day_start_utc(days: pd.Index, tz: str) -> pd.DatetimeIndex:
    unique = pd.Index(days.unique())
    starts = {d: pd.Timestamp(d).tz_localize(tz).tz_convert("UTC") for d in unique}
    return pd.DatetimeIndex([starts[d] for d in days])


def _daily_hour_matrix(series: pd.Series, tz: str) -> pd.DataFrame:
    """Local day x local hour matrix (the repeated autumn hour is averaged)."""
    days, hours = _local_day_and_hour(pd.DatetimeIndex(series.index), tz)
    frame = pd.DataFrame({"day": days, "hour": hours, "v": series.to_numpy()})
    return frame.pivot_table(index="day", columns="hour", values="v", aggfunc="mean")


def _lookup(
    matrix: pd.DataFrame,
    days: pd.Index,
    cols: np.ndarray,
    tz: str | None = None,
    per_hour: int = 1,
) -> np.ndarray:
    """Values of ``matrix`` at (day, column); columns are local hours x ``per_hour``.

    With ``tz`` given, a column that does not exist on its source day because
    the clocks went forward (local 02:00 on the 23-hour day) takes the value of
    the same position in the first hour after the gap. That value belongs to
    the same, already published source day, so no information is added; without
    it the target row would be dropped on the four days after every change.
    """
    stacked = matrix.stack(future_stack=True)
    cols = np.asarray(cols)
    keys0 = pd.MultiIndex.from_arrays([days, cols])
    out = stacked.reindex(keys0).to_numpy(dtype="float64", copy=True)
    if tz is None:
        return out
    gaps = spring_gap_hours(pd.Index(days).unique(), tz)
    if not gaps:
        return out
    gap_hour = np.array([gaps.get(d, -1) for d in days])
    fix = np.isnan(out) & (cols // per_hour == gap_hour)
    if fix.any():
        alt_cols = (gap_hour + 1) * per_hour + cols % per_hour
        keys = pd.MultiIndex.from_arrays([pd.Index(days)[fix], alt_cols[fix]])
        out[fix] = stacked.reindex(keys).to_numpy(dtype="float64")
    return out


def _shift_days(days: pd.Index, k: int) -> pd.Index:
    shifted: list[Any] = [d - dt.timedelta(days=k) for d in days]
    out: pd.Index = pd.Index(shifted)
    return out


def _day_end_ts(days: pd.Index, tz: str) -> pd.Series:
    """UTC start of the last hour of each local day."""
    next_start = _day_start_utc(pd.Index([d + dt.timedelta(days=1) for d in days]), tz)
    return pd.Series(next_start - pd.Timedelta(hours=1))


# ---------------------------------------------------------------------- builders
def build_day_ahead_table(
    hourly: pd.DataFrame,
    cfg: PlatformConfig,
    *,
    include_res_forecasts: bool = False,
    task: str = "day_ahead",
) -> FeatureTable:
    """Feature table for next-day hourly price forecasts (origin D-1 12:00).

    Args:
        hourly: hourly market data on a UTC grid (columns from the data store).
        cfg: platform config (availability rules, time zone).
        include_res_forecasts: add day-ahead wind and solar forecasts, which
            are published after gate closure; such columns are marked as
            ``assumed_available`` and the run must be labelled a sensitivity.
    """
    tz = cfg.market.timezone
    idx = pd.DatetimeIndex(hourly.index)
    days, hours = _local_day_and_hour(idx, tz)
    price = hourly[PRICE]
    pmat = _daily_hour_matrix(price, tz)
    X = calendar_features(idx, tz)
    sources: dict[str, FeatureSource] = {c: FeatureSource(None, None) for c in X.columns}

    def add(col: str, values: np.ndarray | pd.Series, series: str, latest: pd.Series) -> None:
        X[col] = np.asarray(values, dtype="float64")
        sources[col] = FeatureSource(series, pd.Series(latest.to_numpy(), index=idx))

    for k in (1, 2, 3, 7):
        src_days = _shift_days(days, k)
        add(
            f"price_d{k}_same_hour",
            _lookup(pmat, src_days, hours, tz),
            PRICE,
            _day_end_ts(src_days, tz),
        )
    d1 = _shift_days(days, 1)
    d1_end = _day_end_ts(d1, tz)
    stats = pmat.agg(["mean", "min", "max", "std"], axis=1)
    for stat in ("mean", "min", "max", "std"):
        add(f"price_d1_{stat}", stats[stat].reindex(d1).to_numpy(), PRICE, d1_end)
    add("price_d1_last_hour", pmat[23].reindex(d1).to_numpy(), PRICE, d1_end)
    roll7 = stats["mean"].rolling(7, min_periods=7).mean()
    add("price_7d_mean", roll7.reindex(d1).to_numpy(), PRICE, d1_end)

    day_end_d = _day_end_ts(days, tz)
    if "load_forecast" in hourly:
        lf = hourly["load_forecast"]
        add("load_forecast", lf.to_numpy(), "load_forecast", pd.Series(idx))
        lf_day = lf.groupby(np.asarray(days)).mean()
        add("load_forecast_day_mean", lf_day.reindex(days).to_numpy(), "load_forecast", day_end_d)
        lf_mat = _daily_hour_matrix(lf, tz)
        add(
            "load_forecast_change_d7",
            lf.to_numpy() - _lookup(lf_mat, _shift_days(days, 7), hours, tz),
            "load_forecast",
            pd.Series(idx),
        )
    if "residual_load" in hourly:
        rmat = _daily_hour_matrix(hourly["residual_load"], tz)
        d2 = _shift_days(days, 2)
        add(
            "residual_load_d2_same_hour",
            _lookup(rmat, d2, hours, tz),
            "residual_load",
            _day_end_ts(d2, tz),
        )

    assumed: set[str] = set()
    notes: list[str] = []
    if include_res_forecasts:
        needed = ["wind_onshore_forecast", "wind_offshore_forecast", "solar_forecast"]
        missing = [c for c in needed if c not in hourly]
        if missing:
            raise KeyError(f"sensitivity run needs {missing}")
        res = hourly[needed].sum(axis=1, min_count=3)
        for c in needed:
            add(c, hourly[c].to_numpy(), c, pd.Series(idx))
            assumed.add(c)
        add("res_forecast_total", res.to_numpy(), "solar_forecast", pd.Series(idx))
        assumed.add("res_forecast_total")
        if "load_forecast" in hourly:
            add(
                "residual_load_forecast",
                (hourly["load_forecast"] - res).to_numpy(),
                "solar_forecast",
                pd.Series(idx),
            )
            assumed.add("residual_load_forecast")
        notes.append(
            "Sensitivity: wind and solar day-ahead forecasts are published by D-1 18:00, "
            "after gate closure, and are assumed available at D-1 12:00."
        )

    origin = pd.Series([day_ahead_decision_time(d, tz) for d in days], index=idx, name="origin_utc")
    table = FeatureTable(
        task=task,
        X=X,
        y=price.rename("actual"),
        origin=origin,
        reference=X["price_d1_same_hour"].rename("reference"),
        sources=sources,
        assumed_available=frozenset(assumed),
        notes=notes,
    )
    assert_no_leakage(table, cfg)
    return _complete_rows(table)


def build_hours_ahead_table(
    hourly: pd.DataFrame, cfg: PlatformConfig, horizon_hours: int, task: str | None = None
) -> FeatureTable:
    """Feature table for an ``h``-hours-ahead forecast with hourly rolling origin.

    Origin of target hour t is ``t - h``. Prices are treated as observed in
    real time; other inputs follow their publication rules, and a candidate
    feature that would break them for any row is dropped (and noted).
    """
    h = int(horizon_hours)
    if h < 1:
        raise ValueError("horizon_hours must be >= 1")
    tz = cfg.market.timezone
    idx = pd.DatetimeIndex(hourly.index)
    grid = pd.date_range(idx.min(), idx.max(), freq="h", tz="UTC")
    price = hourly[PRICE].reindex(grid)
    X = calendar_features(grid, tz)
    sources: dict[str, FeatureSource] = {c: FeatureSource(None, None) for c in X.columns}
    ts = pd.Series(grid, index=grid)

    def add(col: str, values: pd.Series | np.ndarray, series: str, latest: pd.Series) -> None:
        X[col] = np.asarray(values, dtype="float64")
        sources[col] = FeatureSource(series, pd.Series(latest.to_numpy(), index=grid))

    lags = sorted({h, h + 1, h + 2, max(24, h), max(48, h), max(168, h)})
    for lag in lags:
        add(f"price_lag_{lag}", price.shift(lag), PRICE, ts - pd.Timedelta(hours=lag))
    known = price.shift(h)
    for window in (24, 168):
        latest = ts - pd.Timedelta(hours=h)
        add(
            f"price_mean_{window}h", known.rolling(window, min_periods=window).mean(), PRICE, latest
        )
        add(f"price_std_{window}h", known.rolling(window, min_periods=window).std(), PRICE, latest)

    origin = (ts - pd.Timedelta(hours=h)).rename("origin_utc")
    table = FeatureTable(
        task=task or f"next_{h}h",
        X=X,
        y=price.rename("actual"),
        origin=origin,
        reference=X[f"price_lag_{h}"].rename("reference"),
        sources=sources,
        realtime_series=frozenset({PRICE}),
        notes=["Statistical study: prices treated as observed in real time."],
    )
    if "load_forecast" in hourly:
        add("load_forecast", hourly["load_forecast"].reindex(grid), "load_forecast", ts)
        late = leakage_violations(table, cfg).get("load_forecast", 0)
        if late:
            table.X = X.drop(columns="load_forecast")
            del sources["load_forecast"]
            table.notes.append(
                f"load_forecast dropped: not yet published at origin for {late} rows."
            )
    assert_no_leakage(table, cfg)
    return _complete_rows(table)


def _complete_rows(table: FeatureTable) -> FeatureTable:
    """Keep rows with a target and every feature present (no imputation)."""
    ok = table.X.notna().all(axis=1) & table.y.notna()
    dropped = int((~ok).sum())
    if dropped:
        table.notes.append(f"{dropped} rows dropped for missing inputs or target.")
    return table.subset(ok.to_numpy())
