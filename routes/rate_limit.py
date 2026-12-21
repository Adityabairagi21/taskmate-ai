"""A small in-memory sliding-window rate limiter (per client IP)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, jsonify, request


class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > 60:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False, int(60 - (now - hits[0])) + 1
            hits.append(now)
            return True, 0


def rate_limited(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        limiter: RateLimiter = current_app.extensions["rate_limiter"]
        ok, retry_after = limiter.allow(request.remote_addr or "local")
        if not ok:
            resp = jsonify(error=f"Too many requests. Please wait {retry_after} seconds.")
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry_after)
            return resp
        return view(*args, **kwargs)

    return wrapper
