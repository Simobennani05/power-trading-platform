"""Local Parquet store for processed market data.

One wide table per resolution (``market_quarterhour.parquet``,
``market_hour.parquet``) indexed by ``timestamp_utc``. Provenance (source per
series, config fingerprint, update times) is embedded in the Parquet schema
metadata so a file is self-describing.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

_META_KEY = b"powertrade"


class ParquetStore:
    """Read and upsert processed market datasets."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path(self, resolution: str) -> Path:
        return self.root / f"market_{resolution}.parquet"

    def exists(self, resolution: str) -> bool:
        return self.path(resolution).exists()

    def read(
        self,
        resolution: str,
        columns: list[str] | None = None,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        """Load a dataset, optionally restricted to columns and ``[start, end)``."""
        path = self.path(resolution)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run the data pipeline first")
        frame = pd.read_parquet(path, columns=columns)
        if start is not None:
            frame = frame[frame.index >= start]
        if end is not None:
            frame = frame[frame.index < end]
        return frame

    def metadata(self, resolution: str) -> dict[str, Any]:
        """Embedded provenance metadata (empty dict if none)."""
        path = self.path(resolution)
        if not path.exists():
            return {}
        raw = pq.read_schema(path).metadata or {}
        return json.loads(raw[_META_KEY]) if _META_KEY in raw else {}

    def write(self, frame: pd.DataFrame, resolution: str, metadata: dict[str, Any]) -> Path:
        """Write a dataset atomically with embedded metadata."""
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            raise ValueError("frame must have a tz-aware DatetimeIndex")
        frame = _with_unit(frame)
        if frame.index.has_duplicates:
            raise ValueError("frame index has duplicate timestamps")
        self.root.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pandas(frame.sort_index(), preserve_index=True)
        schema_meta = dict(table.schema.metadata or {})
        schema_meta[_META_KEY] = json.dumps(metadata, default=str).encode()
        table = table.replace_schema_metadata(schema_meta)
        path = self.path(resolution)
        tmp = path.with_name(path.name + ".tmp")
        pq.write_table(table, tmp, compression="zstd")
        tmp.replace(path)
        logger.info("wrote %s (%d rows, %d columns)", path, len(frame), frame.shape[1])
        return path

    def upsert(self, frame: pd.DataFrame, resolution: str, metadata: dict[str, Any]) -> Path:
        """Merge ``frame`` into the stored dataset; new non-missing values win.

        Series provenance in ``metadata["series"]`` is merged per series key.
        """
        if not self.exists(resolution):
            return self.write(frame, resolution, metadata)
        old = self.read(resolution)
        # Align the time unit first: frames built from different sources can
        # carry s, us or ns resolution, and pandas then merges into an object index.
        merged = _with_unit(frame).combine_first(_with_unit(old))
        old_meta = self.metadata(resolution)
        series_meta = {**old_meta.get("series", {}), **metadata.get("series", {})}
        merged_meta = {**old_meta, **metadata, "series": series_meta}
        return self.write(merged, resolution, merged_meta)


def _with_unit(
    frame: pd.DataFrame, unit: Literal["s", "ms", "us", "ns"] = "us"
) -> pd.DataFrame:
    """Same frame with its DatetimeIndex in ``unit`` (Parquet stores microseconds)."""
    if isinstance(frame.index, pd.DatetimeIndex) and frame.index.unit != unit:
        return frame.set_axis(frame.index.as_unit(unit), axis=0)
    return frame
