"""Observing every request the client sends."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class CallRecord:
    """One attempt at one request, as passed to an ``on_call`` hook.

    A request that is retried produces one record per attempt, all with the
    same ``request_id``. Write them to a table and you can answer "how slow
    was SBSYS this afternoon, and on which call" from your own data — and
    hand the SBSYS operators the correlation ids to look up in theirs.

    Attributes:
        request_id: Correlation id, as sent in ``X-Correlation-Id``.
        host: Base URL of the host the request went to.
        method: HTTP method.
        path: Request path, without the host. Ids only, no personal data —
            unless a caller put some in the path.
        status_code: HTTP status, or ``None`` if no response was received.
        duration_ms: Time from sending to the response, in milliseconds.
        attempt: Attempt number, starting at 1.
        error: The network error, redacted, when there was no response.
    """

    request_id: str
    host: str
    method: str
    path: str
    status_code: int | None
    duration_ms: int
    attempt: int
    error: str | None = None


CallHook = Callable[[CallRecord], None]
"""Signature of an ``on_call`` hook. Exceptions it raises are logged and
swallowed: an observer must never break the request it observes."""
