# src/sbsys/tekst.py
"""Small text helpers every project talking to SBSYS ends up writing.

CPR numbers, logins and names arrive from other systems in several spellings.
Compare them through these functions rather than as raw strings.
"""

from __future__ import annotations

import re

from sbsys.resources._base import cifre, normaliser_cpr, normaliser_logon

__all__ = [
    "az_identer",
    "cifre",
    "find_az",
    "normaliser_cpr",
    "normaliser_logon",
    "samme_navn",
    "uden_parentes",
]

# "az" + 5 or 6 characters, as a word of its own. Both lengths occur.
_AZ = re.compile(r"(?<![a-z0-9])(az[a-z0-9]{5,6})(?![a-z0-9])", re.IGNORECASE)
_PARENTES_TIL_SIDST = re.compile(r"\s*\([^()]*\)\s*$")


def find_az(tekst: str | None) -> str | None:
    """Find the first AZ ident (Aarhus Kommune's user id) in a text.

    Source systems often show users as ``"Anne Andersen (az12345)"``, or as
    the bare ident. The ident is what SBSYS has as ``LogonId``.

    Args:
        tekst: Any text, e.g. a caseworker field.

    Returns:
        The ident in lower case, or ``None`` when there is none — e.g.
        ``"Systemkonto (Inaktiv)"``.
    """
    match = _AZ.search(tekst or "")
    return match.group(1).casefold() if match else None


def az_identer(tekst: str | None) -> set[str]:
    """Find every AZ ident in a text.

    Args:
        tekst: Any text, e.g. a value-list option ``"Navn (az12345)"``.

    Returns:
        The idents in lower case. Empty when there are none.
    """
    return {m.casefold() for m in _AZ.findall(tekst or "")}


def uden_parentes(tekst: str) -> str:
    """Remove one trailing parenthesis, and the space before it.

    ``"MBU Systemkonto (svr_rpa_sbsysp01)"`` → ``"MBU Systemkonto"``. Value
    lists maintained by people tend to add a login or a note in brackets to
    an otherwise known name.

    Args:
        tekst: The text.

    Returns:
        The text without its final parenthesis, stripped.
    """
    return _PARENTES_TIL_SIDST.sub("", tekst).strip()


def samme_navn(a: str | None, b: str | None) -> bool:
    """Compare two names the way a person would.

    Case, surrounding and repeated spaces, and one trailing parenthesis on
    either side are ignored.

    Args:
        a: One name.
        b: The other.

    Returns:
        Whether they name the same thing.
    """

    def norm(tekst: str | None) -> str:
        """Normalise one side.

        Args:
            tekst: The name.

        Returns:
            The comparable form.
        """
        return " ".join(uden_parentes(tekst or "").split()).casefold()

    return bool(norm(a)) and norm(a) == norm(b)
