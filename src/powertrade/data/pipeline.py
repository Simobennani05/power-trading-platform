"""Command-line pipeline: download, clean, validate and store market data.

Examples::

    # Full history (DE-LU zone start to today), all series
    python -m powertrade.data.pipeline --start 2018-10-01

    # Update the last two weeks of prices and load only
    python -m powertrade.data.pipeline --start 2026-11-23 --series price_da load

    # Rebuild from the local raw cache without network access
    python -m powertrade.data.pipeline --start 2024-01-01 --end 2024-02-01 --offline
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Sequence
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from powertrade.config.loader import PROJECT_ROOT, load_config
from powertrade.data.data_loader import build_dataset, save_build
from powertrade.data.errors import DataError

logger = logging.getLogger("powertrade.pipeline")


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(value)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="powertrade-data",
        description="Download, clean, validate and store German power-market data.",
    )
    parser.add_argument("--config", default=None, help="YAML config (default: config/default.yaml)")
    parser.add_argument(
        "--start",
        type=_date,
        default=None,
        help="first local delivery day (default: DE-LU zone start)",
    )
    parser.add_argument(
        "--end",
        type=_date,
        default=None,
        help="end delivery day, exclusive (default: today, Europe/Berlin)",
    )
    parser.add_argument("--series", nargs="+", default=None, help="series keys (default: all)")
    parser.add_argument(
        "--offline", action="store_true", help="use only the local raw cache, no network"
    )
    parser.add_argument(
        "--refresh", action="store_true", help="re-download even data the cache treats as final"
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the pipeline; returns a process exit code."""
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    load_dotenv(PROJECT_ROOT / ".env")
    cfg = load_config(args.config)
    start = args.start or cfg.market.zone_start
    end = args.end or dt.datetime.now(ZoneInfo(cfg.market.timezone)).date()
    if end <= start:
        logger.error("--end must be after --start")
        return 2
    logger.info("building %s to %s (end exclusive)", start, end)
    try:
        result = build_dataset(
            cfg, start, end, keys=args.series, offline=args.offline, refresh=args.refresh
        )
    except DataError as exc:
        logger.error("pipeline failed: %s", exc)
        return 1
    paths = save_build(cfg, result)
    for key, reason in result.skipped.items():
        logger.warning("skipped %s: %s", key, reason)
    for res, report in result.reports.items():
        frame = report.to_frame()
        if frame.empty:
            continue
        logger.info("[%s] quality %s", res, report.status.upper())
        for series_key, row in frame.iterrows():
            logger.info(
                "  %-24s %-14s coverage %7.3f%%  %s",
                series_key,
                row["source"],
                100 * row["coverage"],
                row["issues"] or "",
            )
    for res, path in paths.items():
        logger.info("stored %s -> %s", res, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
