# src/sbsys/resources/opslag.py
"""Lookup data: case templates, users and status lists.

These are per-installation configuration rather than a fixed vocabulary, so
ids differ between municipalities and between test and production. Look them
up instead of hard-coding them.
"""

from __future__ import annotations

import threading
from functools import lru_cache
from typing import Any

from sbsys._transport.http import Transport
from sbsys.errors import SbsysNotFoundError
from sbsys.models.bruger import BrugerInformation
from sbsys.models.sag import Sagsbehandler, Sagsstatus
from sbsys.resources._base import Resource, normaliser_logon, raekker


class Opslag(Resource):
    """Lookup operations. Reached as ``client.opslag``.

    Lookup data changes rarely, so some results are cached for the lifetime of
    the client. A long-running process will not see a configuration change
    until it is restarted.
    """

    def __init__(self, transport: Transport, *, logon: str | None = None) -> None:
        """Bind the resource to a transport.

        Args:
            transport: The web API's transport.
            logon: The login the client authenticates as, for
                :meth:`egen_bruger`.
        """
        super().__init__(transport)
        self._logon = logon
        self._brugere: dict[str, Sagsbehandler | None] = {}
        self._egen: Sagsbehandler | None = None
        self._laas = threading.Lock()

    def sagsskabeloner(self) -> list[dict[str, Any]]:
        """List every case template in the installation.

        Returned as raw dicts rather than models, because template shape
        varies a great deal between installations and there is no useful
        common subset to pin down.

        Returns:
            The templates, as SBSYS returns them.
        """
        data = self._t.json("GET", "/api/sagsskabelon")
        return list(data or [])

    def sagsskabelon(self, skabelon_id: int) -> dict[str, Any]:
        """Fetch one case template.

        Args:
            skabelon_id: Template id.

        Returns:
            The template, as SBSYS returns it.

        Raises:
            SbsysNotFoundError: If no template has that id.
        """
        return dict(self._t.json("GET", f"/api/sagsskabelon/{skabelon_id}"))

    def statusser(self) -> list[Sagsstatus]:
        """List the case statuses configured in the installation.

        Returns:
            Every status, in the order SBSYS returned them.
        """
        data = self._t.json("GET", "/api/sag/sagStatusList")
        return [Sagsstatus.model_validate(r) for r in data or []]

    def find_brugere(self, soegetekst: str) -> list[Sagsbehandler]:
        """Search for users by name or login.

        SBSYS' search is a filter where every given field must match, so the
        name and the login are searched separately and the results merged.

        Args:
            soegetekst: Free-text search. SBSYS matches substrings, so short
                input can return many users.

        Returns:
            Matching users without duplicates, or an empty list.
        """
        fundne: dict[int, Sagsbehandler] = {}
        for felt in ("LogonId", "Navn"):
            data = self._t.json("POST", "/api/bruger/search", json={felt: soegetekst}, retry=True)
            for r in data or []:
                bruger = Sagsbehandler.model_validate(r)
                fundne.setdefault(bruger.id, bruger)
        return list(fundne.values())

    @lru_cache(maxsize=256)  # noqa: B019
    def bruger_id_for_initialer(self, initialer: str) -> int:
        """Resolve a caseworker's initials to their SBSYS user id.

        Case creation wants a user id, but what a human knows is the initials.
        Results are cached for the lifetime of the client, since the mapping
        is stable.

        Args:
            initialer: Login initials. Matched case-insensitively, and only on
                an exact match — a substring hit from the underlying search is
                not accepted.

        Returns:
            The user id.

        Raises:
            SbsysNotFoundError: If no user has exactly those initials.
        """
        data = self._t.json("POST", "/api/bruger/search", json={"LogonId": initialer}, retry=True)
        brugere = [Sagsbehandler.model_validate(r) for r in data or []]
        traef = [b for b in brugere if (b.initialer or "").lower() == initialer.lower()]
        if not traef:
            raise SbsysNotFoundError(404, "POST", "/api/bruger/search", f"No user: {initialer}")
        return traef[0].id

    def bruger_for_logon(self, logon: str) -> Sagsbehandler | None:
        r"""Find the SBSYS user with exactly this login, or ``None``.

        The login is normalised first, so ``DOMAIN\az12345``,
        ``az12345@example.dk`` and ``AZ12345`` all find the same user. SBSYS'
        search matches substrings; only an exact match on ``LogonId`` counts,
        and two exact matches count as none — guessing between them would
        put a case on the wrong person.

        The answer is remembered for the client's lifetime, "not found"
        included, so looking up the same caseworker for thousands of cases
        costs one request.

        Args:
            logon: A login, in any of the forms above.

        Returns:
            The user, or ``None``.
        """
        noegle = normaliser_logon(logon)
        if not noegle:
            return None
        with self._laas:
            if noegle in self._brugere:
                return self._brugere[noegle]
        data = self._t.json(
            "POST", "/api/bruger/search", json={"LogonId": noegle}, retry=True, accept=(404,)
        )
        traef = [
            Sagsbehandler.model_validate(r)
            for r in raekker(data)
            if normaliser_logon(str(r.get("LogonId") or "")) == noegle
        ]
        bruger = traef[0] if len(traef) == 1 else None
        with self._laas:
            self._brugere[noegle] = bruger
        return bruger

    def brugerinformation(self, logon: str) -> BrugerInformation | None:
        r"""Fetch a user and the security groups they are in, or ``None``.

        Answers "which security groups is this user in?", the other half of
        "can this user open this protected case?" (the case's half is
        :meth:`~sbsys.resources.sager.Sager.hent_adgangsliste`). The group ids
        are the same in both.

        The login is normalised first, like :meth:`bruger_for_logon`. Unlike
        that method, the answer is not cached: group membership changes, and a
        caller that needs it fresh should get it fresh.

        Args:
            logon: A login, e.g. ``az12345``, ``DOMAIN\az12345`` or
                ``AZ12345``.

        Returns:
            The user, or ``None`` if SBSYS has no user with that login.
        """
        noegle = normaliser_logon(logon)
        if not noegle:
            return None
        data = self._t.json(
            "GET",
            "/api/bruger/information",
            params={"logonid": noegle},
            retry=True,
            accept=(404,),
        )
        if not isinstance(data, dict) or data.get("Id") is None:
            return None
        return BrugerInformation.model_validate(data)

    def mig(self) -> Sagsbehandler:
        """The user the client is logged in as, according to SBSYS.

        ``GET /api/bruger/me`` answered ``500`` in one production installation
        (07-12-2026). :meth:`egen_bruger` works around that.

        Returns:
            The user.
        """
        return Sagsbehandler.model_validate(self._t.json("GET", "/api/bruger/me"))

    def egen_bruger(self) -> Sagsbehandler:
        """The user the client acts as: by login first, then ``/me``.

        Looks up the configured ``SBSYS_USERNAME`` like any other user, and
        only falls back to :meth:`mig` when that does not give exactly one
        match. Typically used as the fallback caseworker when a source
        system's caseworker is not an SBSYS user. Remembered for the client's
        lifetime.

        Returns:
            The user.

        Raises:
            SbsysAPIError: If neither lookup works.
        """
        if self._egen is None:
            bruger = self.bruger_for_logon(self._logon) if self._logon else None
            self._egen = bruger or self.mig()
        return self._egen

    def afdelinger(self) -> list[dict[str, Any]]:
        """List every employment unit (ansættelsessted).

        Raw dicts, like the templates: the shape varies between installations.
        The ``Id`` is what case creation takes as ``ansaettelsessted_id``.

        Returns:
            The units, as SBSYS returns them.
        """
        return raekker(self._t.json("GET", "/api/ansaettelsessted/alle"))

    def dokumentarter(self) -> list[dict[str, Any]]:
        """List the document types (dokumentarter).

        The ``Id`` is what journalising takes as ``dokumentart_id``.

        Returns:
            The types, as SBSYS returns them.
        """
        return raekker(self._t.json("GET", "/api/dokumentarter/alle"))
