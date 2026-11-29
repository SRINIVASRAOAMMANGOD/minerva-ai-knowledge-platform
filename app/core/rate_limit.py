"""
app/core/rate_limit.py
Lightweight, thread-safe sliding-window rate limiter for authentication and upload routes.
"""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check(self, key: str, *, limit: int, window_seconds: int = 60) -> None:
        if os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() != "true":
            return
        if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("ENFORCE_RATE_LIMIT_IN_TESTS") != "1":
            return
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._buckets) > 5000:
                self._buckets.clear()
            q = self._buckets[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please slow down and try again shortly.",
                    headers={"Retry-After": str(window_seconds)},
                )
            q.append(now)


_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    _limiter.reset()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_auth(request: Request) -> None:
    limit = int(os.getenv("AUTH_RATE_LIMIT_PER_MIN", "30"))
    _limiter.check(f"auth:{_client_ip(request)}", limit=limit, window_seconds=60)


def rate_limit_upload(request: Request) -> None:
    limit = int(os.getenv("UPLOAD_RATE_LIMIT_PER_MIN", "20"))
    _limiter.check(f"upload:{_client_ip(request)}", limit=limit, window_seconds=60)
