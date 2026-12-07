"""Raw response cache with provenance sidecars.

Every downloaded payload is stored byte for byte under ``data/raw`` next to a
``.meta.json`` sidecar recording URL, download time, size and SHA-256. Runs
can then be reproduced offline from exactly the bytes that were used.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CacheEntryMeta:
    """Provenance of one cached payload."""

    url: str
    fetched_at_utc: str
    sha256: str
    n_bytes: int

    @property
    def fetched_at(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.fetched_at_utc)


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class RawCache:
    """File-system cache keyed by relative paths such as ``smard/4169/...json``."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _paths(self, key: str) -> tuple[Path, Path]:
        if key.startswith("/") or ".." in Path(key).parts:
            raise ValueError(f"invalid cache key {key!r}")
        path = self.root / key
        return path, path.with_name(path.name + ".meta.json")

    def get(self, key: str) -> tuple[bytes, CacheEntryMeta] | None:
        """Return cached bytes and metadata, or ``None`` if absent or corrupt."""
        path, meta_path = self._paths(key)
        if not path.exists() or not meta_path.exists():
            return None
        content = path.read_bytes()
        meta = CacheEntryMeta(**json.loads(meta_path.read_text(encoding="utf-8")))
        if sha256_hex(content) != meta.sha256:
            logger.warning("cache entry %s failed its checksum; ignoring it", key)
            return None
        return content, meta

    def put(
        self, key: str, content: bytes, url: str, fetched_at: dt.datetime | None = None
    ) -> CacheEntryMeta:
        """Store bytes atomically and return their metadata."""
        path, meta_path = self._paths(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        when = fetched_at or dt.datetime.now(dt.UTC)
        meta = CacheEntryMeta(
            url=url,
            fetched_at_utc=when.isoformat(),
            sha256=sha256_hex(content),
            n_bytes=len(content),
        )
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(path)
        meta_path.write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")
        return meta


def is_fresh(meta: CacheEntryMeta, now: dt.datetime, max_age_hours: float) -> bool:
    """Whether a cached entry is younger than ``max_age_hours``."""
    return now - meta.fetched_at < dt.timedelta(hours=max_age_hours)
