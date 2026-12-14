"""Content-hash based local cache for M0 ("analyse once, cache forever")."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def sha256_file(
    path: Path,
    chunk_size: int = 4 * 1024 * 1024,
    progress_cb: Callable[[float], None] | None = None,
) -> str:
    """Compute SHA-256 hex digest of a file without loading it all into memory."""
    digest = hashlib.sha256()
    total_size = path.stat().st_size if progress_cb else 0
    read_bytes = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            if progress_cb and total_size > 0:
                read_bytes += len(chunk)
                progress_cb(min(1.0, read_bytes / total_size))
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_json(payload: Any) -> str:
    """Compute deterministic SHA-256 hex digest of a JSON-serializable object."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class LocalCache:
    """Simple filesystem cache partitioned by namespace and content hash."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, namespace: str, key: str, suffix: str = "") -> Path:
        ns_dir = self.root / namespace
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{key}{suffix}"

    def get_json(self, namespace: str, key: str) -> Any | None:
        target = self.path_for(namespace, key, ".json")
        if not target.exists():
            return None
        return json.loads(target.read_text(encoding="utf-8"))

    def set_json(self, namespace: str, key: str, value: Any) -> Path:
        target = self.path_for(namespace, key, ".json")
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
        tmp.replace(target)
        return target

    def get_model(self, namespace: str, key: str, model_cls: type[T]) -> T | None:
        data = self.get_json(namespace, key)
        if data is None:
            return None
        return model_cls.model_validate(data)

    def set_model(self, namespace: str, key: str, model: BaseModel) -> Path:
        return self.set_json(namespace, key, model.model_dump(mode="json"))
