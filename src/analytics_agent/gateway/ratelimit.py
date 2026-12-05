"""Per-model sliding-window rate limiter (Week 2, Day 2). In-memory, per gateway process."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock


class SlidingWindowLimiter:
    def __init__(self, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.window_s = window_s
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def acquire(self, key: str, limit: int | None) -> float:
        """Take a slot. Returns 0.0 if granted, else the seconds until a slot frees up."""
        if not limit:
            return 0.0
        now = self._clock()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) < limit:
                q.append(now)
                return 0.0
            return max(q[0] + self.window_s - now, 0.001)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()
