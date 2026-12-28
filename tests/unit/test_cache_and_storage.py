"""Unit tests for cache invalidation, hashing, rate limiter, and retry backoff."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from flywire_agent.storage.cache import (
    LocalCache,
    RateLimiter,
    canonical_json_dumps,
    retry_with_backoff,
    sha256_json,
)


def test_canonical_json_and_hash_stability() -> None:
    a = {"b": 2, "a": [1, 2, 3]}
    b = {"a": [1, 2, 3], "b": 2}
    assert canonical_json_dumps(a) == canonical_json_dumps(b)
    assert sha256_json(a) == sha256_json(b)


def test_cache_set_get_and_invalidation(tmp_path: Path) -> None:
    cache = LocalCache(cache_dir=tmp_path, ttl_seconds=60.0)
    assert cache.get("edges", {"id": 1}) is None
    cache.set("edges", {"id": 1}, {"syn": 42})
    assert cache.get("edges", {"id": 1}) == {"syn": 42}
    assert cache.stats.hits == 1
    assert cache.stats.misses == 1
    removed = cache.invalidate("edges")
    assert removed == 1
    assert cache.get("edges", {"id": 1}) is None


def test_cache_ttl_expiration(tmp_path: Path) -> None:
    cache = LocalCache(cache_dir=tmp_path, ttl_seconds=0.01)
    cache.set("ns", "k", [1, 2])
    time.sleep(0.03)
    assert cache.get("ns", "k") is None


def test_retry_with_backoff_recovers_and_bounds_failures() -> None:
    attempts = {"n": 0}

    def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise TimeoutError("transient timeout")
        return "ok"

    res = retry_with_backoff(flaky, max_attempts=3, base_delay_sec=0.001, rate_limiter=RateLimiter(1000.0))
    assert res == "ok"
    assert attempts["n"] == 3

    def always_fail() -> str:
        raise TimeoutError("outage")

    with pytest.raises(TimeoutError, match="outage"):
        retry_with_backoff(always_fail, max_attempts=2, base_delay_sec=0.001)
