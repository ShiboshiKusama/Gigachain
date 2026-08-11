"""
Simple per-key sliding-window rate limiter for inbound peer messages.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict


class RateLimiter:
    """
    Allow at most ``max_events`` events per ``window_seconds`` for each key
    (typically a peer IP address).
    """

    def __init__(self, max_events: int = 60, window_seconds: float = 10.0):
        if max_events < 1:
            raise ValueError("max_events must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Return True if the event is permitted; False if rate-limited."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._events[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_events:
                return False
            q.append(now)
            return True

    def reset(self, key: str = None) -> None:
        """Clear state for one key, or all keys if key is None."""
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)
