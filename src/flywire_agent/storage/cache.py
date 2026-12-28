"""Deterministic canonical hashing, local disk caching, rate limiting, and backoff retries."""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")


def canonical_json_dumps(obj: Any) -> str:
    """Serialize Python/Pydantic objects deterministically for hashing and manifests."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    """Compute SHA-256 hex digest of canonical JSON representation."""
    return sha256_bytes(canonical_json_dumps(obj).encode("utf-8"))


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    writes: int = 0


class LocalCache:
    """Deterministic key-value disk cache with optional TTL and stats tracking."""

    def __init__(self, cache_dir: Path | str = Path("cache"), ttl_seconds: float | None = None) -> None:
        self.cache_dir = Path(cache_dir)
        self.ttl_seconds = ttl_seconds
        self.stats = CacheStats()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _entry_path(self, namespace: str, key_payload: Any) -> Path:
        key_hash = sha256_json({"namespace": namespace, "key": key_payload})
        ns_dir = self.cache_dir / namespace
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{key_hash}.json"

    def get(self, namespace: str, key_payload: Any) -> Any | None:
        path = self._entry_path(namespace, key_payload)
        if not path.exists():
            self.stats.misses += 1
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.stats.misses += 1
            return None
        if self.ttl_seconds is not None:
            age = time.time() - float(payload.get("stored_at", 0.0))
            if age > self.ttl_seconds:
                self.stats.misses += 1
                return None
        self.stats.hits += 1
        return payload.get("value")

    def set(self, namespace: str, key_payload: Any, value: Any) -> Path:
        path = self._entry_path(namespace, key_payload)
        envelope = {
            "stored_at": time.time(),
            "namespace": namespace,
            "value": value,
        }
        path.write_text(canonical_json_dumps(envelope), encoding="utf-8")
        self.stats.writes += 1
        return path

    def invalidate(self, namespace: str | None = None) -> int:
        removed = 0
        target = self.cache_dir / namespace if namespace else self.cache_dir
        if not target.exists():
            return 0
        for item in target.rglob("*.json"):
            item.unlink(missing_ok=True)
            removed += 1
        return removed


class RateLimiter:
    """Thread-safe minimum-interval rate limiter for external connectome API calls."""

    def __init__(self, max_calls_per_second: float = 4.0) -> None:
        if max_calls_per_second <= 0:
            raise ValueError("max_calls_per_second must be positive.")
        self.min_interval = 1.0 / max_calls_per_second
        self._lock = threading.Lock()
        self._last_call = 0.0

    def acquire(self) -> float:
        with self._lock:
            now = time.monotonic()
            wait_sec = max(0.0, self._last_call + self.min_interval - now)
            if wait_sec > 0:
                time.sleep(wait_sec)
            self._last_call = time.monotonic()
            return wait_sec


def retry_with_backoff(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay_sec: float = 0.25,
    max_delay_sec: float = 5.0,
    retryable_exceptions: tuple[type[Exception], ...] = (TimeoutError, ConnectionError, OSError),
    rate_limiter: RateLimiter | None = None,
    seed: int = 0,
) -> T:
    """Execute fn with bounded exponential backoff and deterministic-seed jitter."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1.")
    rng = random.Random(seed)
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        if rate_limiter is not None:
            rate_limiter.acquire()
        try:
            return fn()
        except retryable_exceptions as exc:
            last_exc = exc
            if attempt == max_attempts:
                break
            delay = min(max_delay_sec, base_delay_sec * (2 ** (attempt - 1)))
            jitter = rng.uniform(0.0, 0.2 * delay)
            time.sleep(delay + jitter)
    assert last_exc is not None
    raise last_exc
