# src/sbsys/resources/_base.py
"""Shared base class and validation helpers for the resource layer."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sbsys._transport.http import Transport
from sbsys.errors import SbsysValidationError

_CPR_RE = re.compile(r"^(\d{6})-?(\d{4})$")


class Resource:
    """Base class for a resource.

    A resource owns one domain area and does nothing but build requests and
    parse responses. All HTTP concerns belong to the transport.
    """

    def __init__(self, transport: Transport) -> None:
        """Bind the resource to a transport.

        Args:
            transport: The shared transport owned by the client. Resources do
                not own the connection pool and must not close it.
        """
        self._t = transport


def normaliser_cpr(cpr: str) -> str:
    """Validate a CPR number and normalise it to ``DDMMYY-NNNN``.

    SBSYS is inconsistent about the hyphen across endpoints, so normalise once
    here rather than at each call site. This checks the format only; it does
    not verify the modulus-11 check digit or that the person exists.

    Args:
        cpr: A CPR number with or without a hyphen.

    Returns:
        The number with a hyphen between the date and the four final digits.

    Raises:
        SbsysValidationError: If the format is wrong. The message deliberately
            does not include the value, since it is personal data that would
            end up in logs and tracebacks.
    """
    match = _CPR_RE.match(cpr.strip())
    if not match:
        raise SbsysValidationError("Invalid CPR number (expected DDMMYY-NNNN)")
    return f"{match.group(1)}-{match.group(2)}"


def normaliser_logon(vaerdi: str) -> str:
    r"""Reduce a login to the bare user name SBSYS stores as ``LogonId``.

    The same account turns up as ``DOMAIN\az12345``, ``az12345@example.dk``
    and ``AZ12345`` depending on where the value came from — AD, an e-mail
    field, a spreadsheet. Comparing raw strings misses all but one.

    Args:
        vaerdi: A login in any of those forms.

    Returns:
        The user name in lower case, without domain or mail suffix.
    """
    return vaerdi.strip().split("\\")[-1].split("@")[0].strip().casefold()


def cifre(vaerdi: str) -> str:
    """Keep only the digits of a CPR or CVR number.

    Args:
        vaerdi: The number, with or without separators.

    Returns:
        The digits alone, for comparing numbers written differently.
    """
    return "".join(c for c in vaerdi if c.isdigit())


def raekker(data: Any) -> list[dict[str, Any]]:
    """Extract result rows, whether SBSYS answered with a list or a page.

    Search endpoints answer ``{"Results": [...]}`` in some versions and a bare
    list in others; some answer ``204`` with no body when nothing matched.

    Args:
        data: The decoded response body.

    Returns:
        The rows that are objects, in order. Empty for anything else.
    """
    if isinstance(data, dict):
        data = data.get("Results")
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict)]


def foerste(data: Any, *navne: str) -> Any:
    """Return the first of several possible keys that has a value.

    SBSYS is not consistent about casing across endpoints and versions —
    ``Id``, ``ID`` and ``id`` all occur for the same thing.

    Args:
        data: A decoded response object.
        *navne: Candidate keys, most likely first.

    Returns:
        The first non-``None`` value, or ``None``.
    """
    if not isinstance(data, dict):
        return None
    for navn in navne:
        if data.get(navn) is not None:
            return data[navn]
    return None


def multipart_fil(
    fil: Path | str | bytes, filnavn: str | None, mime: str | None
) -> tuple[str, bytes, str]:
    """Build the ``file`` part of a multipart upload.

    Args:
        fil: A path to read, or the bytes themselves.
        filnavn: File name to send. Required with bytes; defaults to the
            path's name.
        mime: Content type. Defaults to ``application/octet-stream``, which
            SBSYS accepts for every type it accepts at all.

    Returns:
        ``(file name, bytes, content type)``, as ``httpx`` takes it.

    Raises:
        SbsysValidationError: If bytes are given without a file name.
        OSError: If the path cannot be read.
    """
    if isinstance(fil, bytes):
        if not filnavn:
            raise SbsysValidationError("A file name is required when uploading bytes")
        return filnavn, fil, mime or "application/octet-stream"
    sti = Path(fil)
    return filnavn or sti.name, sti.read_bytes(), mime or "application/octet-stream"


def tidspunkt(vaerdi: date | datetime | str | None) -> str | None:
    """Format a date or time the way SBSYS takes it in a payload.

    Args:
        vaerdi: A date, a datetime, an ISO string, or ``None``.

    Returns:
        ISO 8601 text, a date as midnight, or ``None``.
    """
    if vaerdi is None or isinstance(vaerdi, str):
        return vaerdi
    if isinstance(vaerdi, datetime):
        return vaerdi.isoformat()
    return datetime(vaerdi.year, vaerdi.month, vaerdi.day).isoformat()
