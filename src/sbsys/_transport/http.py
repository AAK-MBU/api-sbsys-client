# src/sbsys/_transport/http.py
"""HTTP layer: retrying, throttling, error translation and redacted logging.

Knows nothing about cases, documents or any other SBSYS concept.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Collection
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from sbsys._transport.auth import SbsysAuth
from sbsys._transport.breaker import FailureCounter
from sbsys._transport.diagnose import certificate_advice, is_certificate_error, is_dns_error
from sbsys._transport.ratelimit import RateLimiter
from sbsys._transport.redact import redact
from sbsys.config import SbsysSettings
from sbsys.errors import (
    SbsysAPIError,
    SbsysCertificateError,
    SbsysConnectionError,
    SbsysDNSError,
    SbsysRateLimitError,
    SbsysServerError,
    error_for_status,
)
from sbsys.hooks import CallHook, CallRecord

logger = logging.getLogger("sbsys")

_IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})

MAX_RETRY_AFTER = 120.0
"""Longest wait honoured from a ``Retry-After`` header, in seconds. A server
asking for more than this is treated as asking for this."""

_backoff = wait_exponential_jitter(initial=0.5, max=8.0)


def _is_retryable(exc: BaseException) -> bool:
    """Decide whether a failed attempt is worth repeating.

    Args:
        exc: The exception the attempt raised.

    Returns:
        ``True`` for ``5xx``, ``429`` and network errors. ``False`` for a host
        name that does not resolve or a certificate that is not trusted:
        repeating those only delays the same answer.
    """
    if isinstance(exc, SbsysDNSError | SbsysCertificateError):
        return False
    return isinstance(exc, SbsysServerError | SbsysRateLimitError | httpx.TransportError)


def _wait(state: RetryCallState) -> float:
    """Wait before the next attempt: ``Retry-After`` if given, else backoff.

    Args:
        state: Tenacity's state for the request being retried.

    Returns:
        Seconds to wait. Backoff is exponential with jitter, so parallel
        workers do not retry in step and hit SBSYS as one wave.
    """
    exc = state.outcome.exception() if state.outcome else None
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        return float(min(max(retry_after, 0.0), MAX_RETRY_AFTER))
    return float(_backoff(state))


def _parse_retry_after(value: str | None) -> float | None:
    """Read a ``Retry-After`` header.

    Args:
        value: The header value: seconds, or an HTTP date.

    Returns:
        Seconds to wait, or ``None`` if the header is absent or unreadable.
    """
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(when.timestamp() - time.time(), 0.0)


class Transport:
    """Thin wrapper around :class:`httpx.Client` for one SBSYS host.

    Owns timeouts, retrying, throttling, translation of HTTP failures into
    :mod:`sbsys.errors`, correlation ids and redacted logging. The resource
    layer only ever calls :meth:`request`, :meth:`json` and :meth:`stream`.

    Several transports — one per host — can share one :class:`SbsysAuth`, and
    with it one token.

    Safe to share between threads: ``httpx.Client`` is thread-safe, and token
    refresh, the rate limiter and the failure counter are guarded by locks.
    """

    def __init__(
        self,
        settings: SbsysSettings,
        client: httpx.Client | None = None,
        *,
        auth: SbsysAuth | None = None,
        base_url: str | None = None,
        on_call: CallHook | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Build the transport and its connection pool.

        Args:
            settings: Connection settings.
            client: Pre-configured HTTP client. Injected by tests; production
                code leaves it out and gets one wired up from ``settings``.
            auth: Shared authentication. When left out, the transport builds
                its own and closes it in :meth:`close`.
            base_url: Host to talk to. Defaults to ``settings.base_url``.
            on_call: Called once per attempt with a :class:`CallRecord`.
            sleep: Sleep used between retries. Injected by tests.
        """
        self._settings = settings
        self._owns_auth = auth is None
        self._auth = auth or SbsysAuth(settings)
        self._base_url = base_url or settings.base_url
        self._on_call = on_call
        self._sleep = sleep
        self._limiter = RateLimiter(settings.rate_limit)
        self._failures = FailureCounter(settings.max_consecutive_failures)
        self._client = client or httpx.Client(
            base_url=self._base_url,
            timeout=settings.timeout,
            verify=settings.httpx_verify(),
            auth=self._auth,
            headers={"Accept": "application/json", "User-Agent": settings.user_agent},
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry: bool | None = None,
        accept: Collection[int] = (),
    ) -> httpx.Response:
        """Send a request and return the response, or raise.

        Retrying defaults to on for idempotent methods and off for everything
        else, because replaying a ``POST`` that creates a case produces
        duplicates. Callers that know better can override it either way: pass
        ``retry=True`` for a search endpoint that happens to use ``POST``, or
        ``retry=False`` for a non-idempotent ``PUT``.

        Every attempt of one request carries the same correlation id in the
        ``X-Correlation-Id`` header.

        Args:
            method: HTTP method. Case-insensitive.
            path: Path relative to the configured base URL, or an absolute URL.
            json: Body to serialise as JSON.
            params: Query string parameters.
            files: Multipart file payload, for document upload.
            data: Form-encoded body.
            headers: Extra request headers.
            retry: Override the default retry decision for this request.
            accept: Unsuccessful statuses to return rather than raise, e.g.
                ``(404,)`` where "not found" is an answer and not an error.

        Returns:
            The response: successful, or with a status listed in ``accept``.

        Raises:
            SbsysAPIError: If SBSYS returns an unsuccessful status, after any
                retries have been exhausted. The concrete subclass depends on
                the status code.
            SbsysConnectionError: If the request never got a response and
                retries did not help. :class:`SbsysDNSError` and
                :class:`SbsysCertificateError` are raised at once.
            SbsysUnavailableError: If ``max_consecutive_failures`` is set and
                this failure reached it.
        """
        method = method.upper()
        should_retry = method in _IDEMPOTENT if retry is None else retry
        attempts = self._settings.max_retries if should_retry else 1
        request_id = f"{self._settings.correlation_prefix}-{uuid.uuid4().hex[:16]}"
        retrying = Retrying(
            stop=stop_after_attempt(attempts),
            wait=_wait,
            retry=retry_if_exception(_is_retryable),
            sleep=self._sleep,
            reraise=True,
        )
        try:
            for attempt in retrying:
                with attempt:
                    response = self._send(
                        method,
                        path,
                        json=json,
                        params=params,
                        files=files,
                        data=data,
                        headers=headers,
                        request_id=request_id,
                        attempt=attempt.retry_state.attempt_number,
                        accept=accept,
                    )
        except Exception as exc:
            if _is_retryable(exc):
                self._failures.failure(exc)
            elif isinstance(exc, SbsysAPIError):
                # A 4xx is about the request; SBSYS itself answered.
                self._failures.success()
            raise
        self._failures.success()
        return response

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send a request and return the parsed response body.

        Args:
            method: HTTP method.
            path: Path relative to the base URL, or an absolute URL.
            **kwargs: Passed through to :meth:`request`.

        Returns:
            The decoded JSON body, ``None`` for an empty response, or the raw
            text when SBSYS answers with a non-JSON content type — which it
            does for some write endpoints.

        Raises:
            SbsysAPIError: If SBSYS returns an unsuccessful status.
        """
        response = self.request(method, path, **kwargs)
        if not response.content:
            return None
        if "json" not in response.headers.get("content-type", ""):
            return response.text
        return response.json()

    def stream(self, method: str, path: str, **kwargs: Any) -> Any:
        """Open a streaming response, for document download.

        The response is not read into memory, so arbitrarily large files can
        be written straight to disk. Unlike :meth:`request`, the status is not
        checked here — the caller decides when to read the body. Not throttled
        or retried.

        Args:
            method: HTTP method.
            path: Path relative to the base URL, or an absolute URL.
            **kwargs: Passed through to ``httpx.Client.stream``.

        Returns:
            A context manager yielding the streaming response.
        """
        return self._client.stream(method, self._url(path), **kwargs)

    def close(self) -> None:
        """Close the connection pool, and the token client if this owns it."""
        self._client.close()
        if self._owns_auth:
            self._auth.close()

    @staticmethod
    def _url(path: str) -> str:
        """Normalise a path so it joins cleanly onto the base URL.

        Args:
            path: A relative path, with or without a leading slash, or an
                absolute URL.

        Returns:
            The absolute URL unchanged, or the path with exactly one leading
            slash.
        """
        return path if path.startswith("http") else "/" + path.lstrip("/")

    def _send(
        self,
        method: str,
        path: str,
        *,
        json: Any,
        params: dict[str, Any] | None,
        files: dict[str, Any] | None,
        data: dict[str, Any] | None,
        headers: dict[str, str] | None,
        request_id: str,
        attempt: int,
        accept: Collection[int],
    ) -> httpx.Response:
        """Perform a single attempt, without retrying.

        Args:
            method: HTTP method, already upper-cased.
            path: Request path or absolute URL.
            json: Body to serialise as JSON.
            params: Query string parameters.
            files: Multipart file payload.
            data: Form-encoded body.
            headers: Extra request headers.
            request_id: Correlation id shared by every attempt of one logical
                request, so retries can be tied together in the log.
            attempt: Attempt number, starting at 1.
            accept: Unsuccessful statuses to return rather than raise.

        Returns:
            The response, if it was successful or its status is accepted.

        Raises:
            SbsysAPIError: If the status was unsuccessful. The body is
                redacted and truncated before being attached.
            SbsysConnectionError: If no response was received.
        """
        url = self._url(path)
        self._limiter.wait()
        logger.debug("sbsys %s %s [%s] attempt %d", method, url, request_id, attempt)
        started = time.monotonic()
        try:
            response = self._client.request(
                method,
                url,
                json=json,
                params=params,
                files=files,
                data=data,
                headers={**(headers or {}), "X-Correlation-Id": request_id},
            )
        except httpx.TransportError as exc:
            self._record(request_id, method, url, None, started, attempt, redact(str(exc)))
            raise self._connection_error(exc, method, url, request_id) from exc

        self._record(request_id, method, url, response.status_code, started, attempt, None)
        if response.is_success or response.status_code in accept:
            return response
        body = redact(response.text)[:2000] if response.text else None
        logger.warning("sbsys %s %s [%s] -> %s", method, url, request_id, response.status_code)
        raise error_for_status(
            response.status_code,
            method,
            url,
            body,
            request_id,
            retry_after=_parse_retry_after(response.headers.get("Retry-After")),
        )

    def _connection_error(
        self, exc: httpx.TransportError, method: str, url: str, request_id: str
    ) -> SbsysConnectionError:
        """Translate a network failure into the matching error type.

        Args:
            exc: The error from ``httpx``.
            method: HTTP method of the failed request.
            url: Path of the failed request.
            request_id: Correlation id of the failed request.

        Returns:
            :class:`SbsysCertificateError`, :class:`SbsysDNSError`, or the
            general :class:`SbsysConnectionError`.
        """
        if is_certificate_error(exc):
            return SbsysCertificateError(certificate_advice(self._base_url), request_id)
        if is_dns_error(exc):
            return SbsysDNSError(
                f"The host name in {self._base_url} could not be resolved. Check the "
                "configured URL, and that this machine can reach the network SBSYS is on.",
                request_id,
            )
        return SbsysConnectionError(
            f"{method} {url} got no response [request-id {request_id}]: "
            f"{type(exc).__name__}: {redact(str(exc))[:300]}",
            request_id,
        )

    def _record(
        self,
        request_id: str,
        method: str,
        url: str,
        status_code: int | None,
        started: float,
        attempt: int,
        error: str | None,
    ) -> None:
        """Pass one attempt to the ``on_call`` hook, if there is one.

        Args:
            request_id: Correlation id.
            method: HTTP method.
            url: Request path.
            status_code: Response status, or ``None`` without a response.
            started: Monotonic time the attempt started.
            attempt: Attempt number.
            error: Redacted network error, if any.
        """
        if self._on_call is None:
            return
        record = CallRecord(
            request_id=request_id,
            host=self._base_url,
            method=method,
            path=url,
            status_code=status_code,
            duration_ms=int((time.monotonic() - started) * 1000),
            attempt=attempt,
            error=error,
        )
        try:
            self._on_call(record)
        except Exception:
            logger.exception("sbsys on_call hook failed; the request is unaffected")
