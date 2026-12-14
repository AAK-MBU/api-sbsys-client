# src/sbsys/logning.py
"""Keeping personal data out of logs."""

from __future__ import annotations

import logging
import re
from typing import Any

from sbsys._transport.redact import redact

__all__ = ["MaskerendeFilter", "masker"]

_CVR = re.compile(r"\b\d{8}\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")


def masker(tekst: str | None) -> str:
    """Mask CPR and CVR numbers, e-mail addresses, tokens and passwords.

    Stricter than :func:`sbsys._transport.redact.redact`, which the client
    uses for its own logging: this one also takes CVR numbers and e-mail
    addresses. Use it on anything leaving your process — log lines, error
    texts written to a database, messages to an orchestrator.

    Any free-standing 8-digit number is treated as a CVR number. That also
    masks some ids; in a log, that is the right side to err on.

    Args:
        tekst: Any text. ``None`` gives an empty string.

    Returns:
        The text with the birth date of a CPR number kept and its last four
        digits masked, and CVR numbers and e-mail addresses replaced.
    """
    if not tekst:
        return ""
    ud = redact(tekst)
    ud = _EMAIL.sub("<email>", ud)
    return _CVR.sub("<cvr>", ud)


class MaskerendeFilter(logging.Filter):
    """A logging filter that masks personal data in every record.

    The last line of defence: an exception text with a CPR number in it would
    otherwise end up wherever your logs are collected. Attach it to the
    handlers that leave the process::

        handler.addFilter(MaskerendeFilter())

    Masks the message and its string arguments. Never drops a record.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Mask the record in place.

        Args:
            record: The log record.

        Returns:
            Always ``True``: the record is kept.
        """
        if isinstance(record.msg, str):
            record.msg = masker(record.msg)
        if isinstance(record.args, dict):
            record.args = {k: _masker_vaerdi(v) for k, v in record.args.items()}
        elif record.args:
            record.args = tuple(_masker_vaerdi(a) for a in record.args)
        return True


def _masker_vaerdi(vaerdi: Any) -> Any:
    """Mask a log argument if it is text.

    Args:
        vaerdi: One argument to a log call.

    Returns:
        The masked text, or the value unchanged when it is not text.
    """
    return masker(vaerdi) if isinstance(vaerdi, str) else vaerdi
