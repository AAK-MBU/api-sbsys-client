"""Client-side rate limiting."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class RateLimiter:
    """Spaces requests at least ``1 / rate`` seconds apart.

    Throttling is not politeness. SBSYS is a production system with
    caseworkers on it, and a batch job running several workers can make it
    slow for them. The limit applies to every request sent through one
    transport, across threads.

    Args:
        rate: Requests per second. ``0`` turns limiting off.
        clock: Monotonic clock. Injected by tests.
        sleep: Sleep function. Injected by tests.
    """

    def __init__(
        self,
        rate: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Prepare the limiter. Nothing waits until :meth:`wait` is called."""
        self._interval = 1.0 / rate if rate > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        """Block until the next request may be sent, then reserve its slot.

        The lock is held while sleeping, so concurrent callers queue up in
        order rather than all waking at once.
        """
        if self._interval <= 0:
            return
        with self._lock:
            now = self._clock()
            if self._next > now:
                self._sleep(self._next - now)
                now = self._clock()
            self._next = max(now, self._next) + self._interval
