"""Saves raw pages and match documents, writing a new document only when the content changed."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1


def content_hash(document: dict) -> str:
    """Hash of the match itself. Fetch metadata must not be in the document yet."""
    text = json.dumps(document, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


class Store:
    def __init__(self, root: Path):
        self.raw = root / "raw"
        self.landing = root / "landing"

    def save_raw(
        self, league: str, match: int | str, page: bytes, fetched_at: datetime, kind: str = "html"
    ) -> Path:
        path = self.raw / league / f"{match}_{fetched_at:%Y%m%dT%H%M%SZ}.{kind}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(page)
        return path

    def latest_hash(self, league: str, match: int) -> str | None:
        files = sorted((self.landing / league).glob(f"{match}_*.json"))
        return files[-1].stem.rsplit("_", 1)[1] if files else None

    def save_document(self, document: dict, fetched_at: datetime) -> Path | None:
        """Path of the new file, or None if nothing changed since the last one."""
        league, match = document["league"], document["source_match_id"]
        digest = content_hash(document)
        if digest == self.latest_hash(league, match):
            return None
        stamp = fetched_at.astimezone(UTC)
        full = {
            "schema_version": SCHEMA_VERSION,
            **document,
            "fetched_at": f"{stamp:%Y-%m-%dT%H:%M:%SZ}",
            "content_hash": digest,
        }
        path = self.landing / league / f"{match}_{stamp:%Y%m%dT%H%M%SZ}_{digest}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(full, ensure_ascii=False) + "\n", encoding="utf-8")
        return path
