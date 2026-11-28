"""On-disk pickle cache for expensive in-season pipeline intermediates."""

from __future__ import annotations

import os
import pickle
from pathlib import Path
from typing import Any

CACHE_VERSION = 1


def file_stamp(path: Path) -> tuple[str, int, int]:
    st = path.stat()
    return (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size))


def cache_enabled() -> bool:
    return os.environ.get("CFB_SKIP_PIPELINE_CACHE", "").strip() not in {
        "1",
        "true",
        "yes",
    }


def load_pickle(path: Path, expected_key: dict[str, Any]) -> Any | None:
    if not cache_enabled() or not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            payload = pickle.load(handle)
    except (OSError, pickle.PickleError, EOFError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != CACHE_VERSION:
        return None
    if payload.get("key") != expected_key:
        return None
    return payload.get("data")


def save_pickle(path: Path, key: dict[str, Any], data: Any) -> None:
    if not cache_enabled():
        return
    payload = {"version": CACHE_VERSION, "key": key, "data": data}
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with tmp.open("wb") as handle:
            pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)
    except OSError:
        if tmp.is_file():
            tmp.unlink(missing_ok=True)
