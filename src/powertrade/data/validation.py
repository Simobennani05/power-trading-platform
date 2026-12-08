"""Data-quality checks and a machine-readable quality report.

Validation **reports**; it never edits data. Each check yields a status
(``ok`` / ``warning`` / ``error``) so the pipeline and the monitoring page can
show exactly what is wrong and where.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from powertrade.config.models import MarketConfig, SeriesConfig
from powertrade.data.preprocessing import CleaningLog
from powertrade.data.timeutils import BERLIN, expected_intervals_per_day

Status = Literal["ok", "warning", "error"]

#: Coverage below which a series is flagged.
COVERAGE_WARNING = 0.99
COVERAGE_ERROR = 0.90
#: Identical consecutive values for this many hours are flagged.
FLATLINE_HOURS = 24


@dataclass
class SeriesQuality:
    """Quality summary of one series in one dataset."""

    key: str
    source: str
    n_expected: int
    n_present: int
    coverage: float
    longest_gap_hours: float
    days_incomplete: int
    n_duplicates: int
    n_conflicting_duplicates: int
    n_below_min: int
    n_above_max: int
    longest_flatline_hours: float
    min_value: float | None
    max_value: float | None
    last_timestamp_utc: str | None
    status: Status = "ok"
    issues: list[str] = field(default_factory=list)


def _longest_run(mask: np.ndarray) -> int:
    """Length of the longest run of True values."""
    best = cur = 0
    for flag in mask:
        cur = cur + 1 if flag else 0
        best = max(best, cur)
    return best


def _longest_flatline(values: pd.Series, ignore_value: float | None) -> int:
    v = values.to_numpy(dtype="float64")
    if len(v) < 2:
        return 0
    same = (v[1:] == v[:-1]) & ~np.isnan(v[1:])
    if ignore_value is not None:
        same &= v[1:] != ignore_value
    run = _longest_run(same)
    return run + 1 if run else 0


def check_series(
    key: str,
    values: pd.Series,
    cfg: SeriesConfig,
    market: MarketConfig,
    minutes: int,
    source: str,
    *,
    log: CleaningLog | None = None,
    tz: str = BERLIN,
) -> SeriesQuality:
    """Run all checks on one cleaned series (complete UTC grid, NaN = missing)."""
    hours_per_step = minutes / 60.0
    present = values.notna()
    n_expected, n_present = len(values), int(present.sum())
    coverage = n_present / n_expected if n_expected else 0.0
    gap = _longest_run((~present).to_numpy())

    resolution = "quarterhour" if minutes == 15 else "hour"
    local_days = pd.Series(pd.DatetimeIndex(values.index).tz_convert(tz).date, index=values.index)
    per_day = present.groupby(local_days).sum()
    expected = {d: expected_intervals_per_day(d, resolution, tz) for d in per_day.index}
    days_incomplete = int(sum(per_day[d] < expected[d] for d in per_day.index))

    lo = cfg.min_value
    hi = cfg.max_value
    if cfg.quantity == "price":
        lo = market.price_floor_eur_mwh if lo is None else lo
        hi = market.price_cap_eur_mwh if hi is None else hi
    n_below = int((values < lo).sum()) if lo is not None else 0
    n_above = int((values > hi).sum()) if hi is not None else 0
    flat = _longest_flatline(values, ignore_value=0.0 if cfg.quantity != "price" else None)

    q = SeriesQuality(
        key=key,
        source=source,
        n_expected=n_expected,
        n_present=n_present,
        coverage=round(coverage, 6),
        longest_gap_hours=gap * hours_per_step,
        days_incomplete=days_incomplete,
        n_duplicates=log.n_duplicates if log else 0,
        n_conflicting_duplicates=log.n_conflicting_duplicates if log else 0,
        n_below_min=n_below,
        n_above_max=n_above,
        longest_flatline_hours=flat * hours_per_step,
        min_value=float(values.min()) if n_present else None,
        max_value=float(values.max()) if n_present else None,
        last_timestamp_utc=str(values[present].index.max()) if n_present else None,
    )
    if n_expected and coverage < COVERAGE_ERROR:
        q.issues.append(f"coverage {coverage:.1%} below {COVERAGE_ERROR:.0%}")
        q.status = "error"
    elif n_expected and coverage < COVERAGE_WARNING:
        q.issues.append(f"coverage {coverage:.2%} below {COVERAGE_WARNING:.0%}")
    if n_below or n_above:
        q.issues.append(f"{n_below} values below {lo}, {n_above} above {hi}")
    if q.n_conflicting_duplicates:
        q.issues.append(f"{q.n_conflicting_duplicates} conflicting duplicate timestamps")
    if q.longest_flatline_hours >= FLATLINE_HOURS:
        q.issues.append(f"flat line of {q.longest_flatline_hours:.1f} h")
    if q.issues and q.status == "ok":
        q.status = "warning"
    return q


@dataclass
class QualityReport:
    """Quality of a whole dataset."""

    resolution: str
    window_start_utc: str
    window_end_utc: str
    created_utc: str
    series: list[SeriesQuality]

    @property
    def status(self) -> Status:
        statuses = {s.status for s in self.series}
        if "error" in statuses:
            return "error"
        return "warning" if "warning" in statuses else "ok"

    def to_frame(self) -> pd.DataFrame:
        rows = [{**asdict(s), "issues": "; ".join(s.issues)} for s in self.series]
        return pd.DataFrame(rows).set_index("key")

    def write(self, directory: Path) -> tuple[Path, Path]:
        """Write ``quality_<resolution>.json`` and ``.csv``; return both paths.

        A build of some series only (for example ``--series id_aep``) replaces
        those series' rows and keeps the rows of the other series from earlier
        builds. Each row carries the window it was checked over.
        """
        directory.mkdir(parents=True, exist_ok=True)
        json_path = directory / f"quality_{self.resolution}.json"
        csv_path = directory / f"quality_{self.resolution}.csv"
        rows = {
            s.key: {
                **asdict(s),
                "window_start_utc": self.window_start_utc,
                "window_end_utc": self.window_end_utc,
                "checked_utc": self.created_utc,
            }
            for s in self.series
        }
        if json_path.exists():
            try:
                earlier = json.loads(json_path.read_text(encoding="utf-8")).get("series", [])
            except (json.JSONDecodeError, AttributeError):
                earlier = []
            kept = {r["key"]: r for r in earlier if isinstance(r, dict) and "key" in r}
            rows = {**{k: v for k, v in kept.items() if k not in rows}, **rows}
        merged = list(rows.values())
        statuses = {r.get("status", "ok") for r in merged}
        status = "error" if "error" in statuses else "warning" if "warning" in statuses else "ok"
        payload = {
            "resolution": self.resolution,
            "created_utc": self.created_utc,
            "status": status,
            "series": merged,
        }
        json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        frame = pd.DataFrame(merged)
        frame["issues"] = frame["issues"].map(lambda v: "; ".join(v) if isinstance(v, list) else v)
        frame.set_index("key").to_csv(csv_path)
        return json_path, csv_path


def new_report(
    resolution: str, start: pd.Timestamp, end: pd.Timestamp, series: list[SeriesQuality]
) -> QualityReport:
    return QualityReport(
        resolution=resolution,
        window_start_utc=str(start),
        window_end_utc=str(end),
        created_utc=dt.datetime.now(dt.UTC).isoformat(),
        series=series,
    )
