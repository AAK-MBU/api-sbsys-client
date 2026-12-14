"""Counting consecutive failures, to stop hammering an SBSYS that is down."""

from __future__ import annotations

import threading

from sbsys.errors import SbsysUnavailableError


class FailureCounter:
    """Raises :class:`SbsysUnavailableError` after too many failures in a row.

    A failure is a request whose retries were all spent on a ``5xx``, a
    ``429`` or a network error. Any answer that shows SBSYS is up — a success,
    or a ``4xx`` about the request itself — resets the count.

    While SBSYS stays down, every further failure raises again; requests are
    still sent, so the first success after recovery resets the count without
    anyone having to intervene.

    Args:
        limit: Failures in a row that make SBSYS count as unavailable. ``0``
            turns the counter off.
    """

    def __init__(self, limit: int) -> None:
        """Start counting from zero."""
        self._limit = limit
        self._count = 0
        self._lock = threading.Lock()

    @property
    def count(self) -> int:
        """Failures in a row so far."""
        return self._count

    def success(self) -> None:
        """Record that SBSYS answered."""
        with self._lock:
            self._count = 0

    def failure(self, exc: BaseException) -> None:
        """Record a failure, and raise if the limit is reached.

        Args:
            exc: The failure, chained as the cause of the raised error.

        Raises:
            SbsysUnavailableError: If this failure reaches the limit.
        """
        with self._lock:
            self._count += 1
            count = self._count
        if self._limit and count >= self._limit:
            raise SbsysUnavailableError(count) from exc
