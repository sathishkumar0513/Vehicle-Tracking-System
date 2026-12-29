"""Rate limiters for auth and export endpoints."""

from __future__ import annotations

import threading
import time
from collections import deque

try:
    import redis
except Exception:  # pragma: no cover
    redis = None


class SlidingWindowLimiter:
    def __init__(self, window_seconds: int = 60, max_keys: int = 10000) -> None:
        self._window = window_seconds
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > self._max_keys:
                self._hits.clear()
            bucket = self._hits.setdefault(key, deque())
            cutoff = now - self._window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisSlidingWindowLimiter:
    """Sliding-window limiter backed by Redis when reachable."""

    def __init__(self, redis_url: str, window_seconds: int = 60, prefix: str = "export_rl") -> None:
        self._window = window_seconds
        self._prefix = prefix
        self._client = None
        if redis is not None:
            try:
                client = redis.Redis.from_url(redis_url, socket_connect_timeout=1, socket_timeout=1)
                client.ping()
                self._client = client
            except Exception:
                self._client = None
        self._fallback = SlidingWindowLimiter(window_seconds=window_seconds)

    def _key(self, key: str) -> str:
        return f"{self._prefix}:{key}"

    def allow(self, key: str, limit: int) -> bool:
        if self._client is None:
            return self._fallback.allow(key, limit)
        redis_key = self._key(key)
        now = time.time()
        cutoff = now - self._window
        try:
            self._client.zremrangebyscore(redis_key, 0, cutoff)
            count = self._client.zcard(redis_key)
            if count >= limit:
                return False
            member = f"{now}:{id(self)}"
            self._client.zadd(redis_key, {member: now})
            self._client.expire(redis_key, self._window)
            return True
        except Exception:
            return self._fallback.allow(key, limit)

    def reset(self) -> None:
        if self._client is None:
            self._fallback.reset()
            return
        try:
            for key in self._client.scan_iter(match=f"{self._prefix}:*"):
                self._client.delete(key)
        except Exception:
            self._fallback.reset()


login_limiter = SlidingWindowLimiter()

try:
    from app.core.config import get_settings

    _redis_url = get_settings().redis_url
except Exception:
    _redis_url = "redis://127.0.0.1:6379/0"

export_limiter = RedisSlidingWindowLimiter(redis_url=_redis_url)
