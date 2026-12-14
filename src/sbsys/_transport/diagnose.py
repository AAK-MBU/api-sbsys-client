"""Telling configuration errors apart from network blips.

``httpx`` wraps the underlying ssl or socket error, so the telling text is
usually two or three levels down the exception chain.
"""

from __future__ import annotations

_CERTIFICATE_SIGNS = (
    "certificate_verify_failed",
    "certificate verify failed",
    "self-signed certificate",
    "self signed certificate",
    "unable to get local issuer certificate",
    "certificate has expired",
    "hostname mismatch",
    "certificate is not valid for",
)

# Platform dependent: Windows says "getaddrinfo failed" (errno 11001), Linux
# "Name or service not known", macOS "nodename nor servname provided".
_DNS_SIGNS = (
    "getaddrinfo failed",
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "no address associated with hostname",
    "11001",
)


def _in_chain(exc: BaseException, signs: tuple[str, ...]) -> bool:
    """Look for any of the signs in the messages along the exception chain.

    Args:
        exc: The exception to inspect.
        signs: Lower-case fragments to look for.

    Returns:
        Whether any message in the chain contains any of the fragments.
    """
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        message = str(current).lower()
        if any(sign in message for sign in signs):
            return True
        current = current.__cause__ or current.__context__
    return False


def is_certificate_error(exc: BaseException) -> bool:
    """Did the request fail because the server certificate was not trusted?

    Args:
        exc: A transport error from ``httpx``.

    Returns:
        Whether it was a certificate verification failure.
    """
    return _in_chain(exc, _CERTIFICATE_SIGNS)


def is_dns_error(exc: BaseException) -> bool:
    """Did the request fail because the host name could not be resolved?

    Args:
        exc: A transport error from ``httpx``.

    Returns:
        Whether it was a failed name lookup.
    """
    return _in_chain(exc, _DNS_SIGNS)


def certificate_advice(host: str) -> str:
    """The message you want the first time a certificate is rejected.

    The ways out are listed with the right one first and the escape hatch
    last, with its price.

    Args:
        host: The host whose certificate was rejected.

    Returns:
        A multi-line explanation.
    """
    return (
        f"The certificate of {host} could not be verified. In this order:\n"
        "  1. Use the operating system's certificate store: SBSYS_VERIFY=system\n"
        "     (a municipal machine usually holds the municipality's root CA already)\n"
        "  2. Point at the root CA: SBSYS_VERIFY=/path/to/ca.pem\n"
        "  3. Get a certificate on the server that can be verified\n"
        "  4. Only for a one-off local test: SBSYS_VERIFY=false. The connection can\n"
        "     then be intercepted, and it carries personal data. Never in production."
    )
