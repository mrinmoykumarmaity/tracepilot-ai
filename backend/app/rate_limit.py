"""In-process sliding-window rate limiter for auth and API routes (no external Redis dependency)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Tuple

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window request limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60, name: str = "default") -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.name = name
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> Tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])))
                return False, 0, retry_after
            dq.append(now)
            remaining = max(0, self.max_requests - len(dq))
            return True, remaining, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Shared limiters (generous for automated tests & local dev; enforceable per client IP)
auth_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60, name="auth")
api_limiter = SlidingWindowRateLimiter(max_requests=300, window_seconds=60, name="api")


def enforce_rate_limit(request: Request, limiter: SlidingWindowRateLimiter, key_suffix: str = "") -> tuple[int, int]:
    """Enforce rate limit for client IP; raise HTTP 429 with Retry-After when exceeded."""
    client_ip = (request.client.host if request.client else "unknown")
    key = f"{limiter.name}:{client_ip}:{key_suffix}" if key_suffix else f"{limiter.name}:{client_ip}"
    allowed, remaining, retry_after = limiter.check(key)
    if not allowed:
        req_id = getattr(request.state, "request_id", "unknown")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error_code": "RATE_LIMITED",
                "message": "Too many requests. Please slow down and retry shortly.",
                "request_id": req_id,
            },
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limiter.max_requests),
                "X-RateLimit-Remaining": "0",
            },
        )
    return limiter.max_requests, remaining
