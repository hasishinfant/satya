"""Tiny in-memory sliding-window rate limiter, used as a FastAPI dependency."""

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    @staticmethod
    def client_id(request: Request) -> str:
        """Who is calling. The client controls everything in X-Forwarded-For except the LAST entry,
        which our own hosting proxy appends, so only that one is trusted, and only when
        TRUST_PROXY=1 says a proxy is really in front of us."""
        direct = request.client.host if request.client else "unknown"
        if os.getenv("TRUST_PROXY") != "1":
            return direct
        fwd = request.headers.get("x-forwarded-for", "")
        return fwd.split(",")[-1].strip() or direct

    def _purge(self, now: float) -> None:
        """Drop clients with no recent hits so the table cannot grow without bound."""
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] > self.window]:
            del self._hits[key]

    def __call__(self, request: Request) -> None:
        client = self.client_id(request)
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 5000:
                self._purge(now)
            q = self._hits[client]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = int(self.window - (now - q[0])) + 1
                raise HTTPException(
                    429, f"Too many requests. Try again in {retry}s.", headers={"Retry-After": str(retry)}
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
