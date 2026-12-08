"""Raw-download layer: every dataset is saved under data/raw/<dataset_id>/ and
recorded in data/raw/MANIFEST.json with its source URL and retrieval date."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

from .config import MANIFEST_PATH, RAW_DIR, USER_AGENT


def _load_manifest() -> list[dict]:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text())
    return []


def _save_manifest(entries: list[dict]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(entries, key=lambda e: (e["dataset_id"], e["retrieved_at"]))
    MANIFEST_PATH.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n")


def http_get(url: str, **kwargs) -> requests.Response:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=120, **kwargs)
    resp.raise_for_status()
    return resp


def fetch(
    dataset_id: str,
    url: str,
    *,
    title: str,
    publisher: str,
    landing_page: str,
    filename: str | None = None,
    data_as_of: str | None = None,
    licence: str | None = None,
    notes: str | None = None,
) -> Path:
    """Download `url` into data/raw/<dataset_id>/<YYYY-MM-DD>_<filename> and log it.

    Re-running on the same day overwrites that day's copy; earlier days are kept so
    that successive tracker versions can be compared later.
    """
    now = datetime.now(timezone.utc)
    filename = filename or url.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    dest = RAW_DIR / dataset_id / f"{now:%Y-%m-%d}_{filename}"
    dest.parent.mkdir(parents=True, exist_ok=True)

    content = http_get(url).content
    dest.write_bytes(content)

    entry = {
        "dataset_id": dataset_id,
        "title": title,
        "publisher": publisher,
        "source_url": url,
        "landing_page": landing_page,
        "retrieved_at": now.isoformat(timespec="seconds"),
        "local_path": str(dest.relative_to(RAW_DIR.parent.parent)),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "data_as_of": data_as_of,
        "licence": licence,
        "notes": notes,
    }
    entries = [
        e
        for e in _load_manifest()
        if not (e["dataset_id"] == dataset_id and e["local_path"] == entry["local_path"])
    ]
    entries.append(entry)
    _save_manifest(entries)
    return dest


def manifest() -> list[dict]:
    return _load_manifest()


def latest_entry(dataset_id: str) -> dict:
    matches = [e for e in _load_manifest() if e["dataset_id"] == dataset_id]
    if not matches:
        raise FileNotFoundError(f"No download recorded for {dataset_id!r}; run the fetch step.")
    return max(matches, key=lambda e: e["retrieved_at"])


def latest_path(dataset_id: str) -> Path:
    return RAW_DIR.parent.parent / latest_entry(dataset_id)["local_path"]
