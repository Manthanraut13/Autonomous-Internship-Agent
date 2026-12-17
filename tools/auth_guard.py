"""
In-memory sliding-window rate limiter for security-sensitive endpoints
(invite redemption, resume uploads, company suggestions, BYO key updates).
"""

import time
from collections import deque
from typing import Callable, Deque, Dict


class LoginRateLimiter:
    """Per-key attempt/failure tracker with a sliding-window lockout.

    In-memory only: suitable for single-process FastAPI deployments.
    """

    def __init__(
        self,
        max_failures: int = 5,
        window_secs: float = 900.0,
        clock: Callable[[], float] = time.time,
    ):
        self.max_failures = max_failures
        self.window_secs = window_secs
        self._clock = clock
        self._failures: Dict[str, Deque[float]] = {}

    def locked_out(self, key: str) -> bool:
        self._prune(key)
        return len(self._failures.get(key, deque())) >= self.max_failures

    def record_failure(self, key: str) -> None:
        self._prune(key)
        self._failures.setdefault(key, deque()).append(self._clock())

    def record_attempt(self, key: str) -> bool:
        """Record an attempt and return True if allowed, False if rate-limited."""
        if self.locked_out(key):
            return False
        self.record_failure(key)
        return True

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)

    def _prune(self, key: str) -> None:
        q = self._failures.get(key)
        if q:
            cutoff = self._clock() - self.window_secs
            while q and q[0] < cutoff:
                q.popleft()


SlidingWindowRateLimiter = LoginRateLimiter
