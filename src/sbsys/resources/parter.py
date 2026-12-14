# src/sbsys/resources/parter.py
"""Parties: looking up citizens and companies."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from sbsys._transport.http import Transport
from sbsys.errors import SbsysAPIError, SbsysNotFoundError, SbsysValidationError
from sbsys.models.part import OprettetPerson, Part
from sbsys.resources._base import Resource, cifre, foerste, normaliser_cpr, raekker

if TYPE_CHECKING:
    from sbsys.hosts import SbsysHost


class Parter(Resource):
    """Party lookups. Reached as ``client.parter``.

    Case creation and party endpoints want SBSYS' internal party id, so a
    lookup here is usually the first call in any workflow that starts from a
    CPR or CVR number.
    """

    def __init__(
        self, transport: Transport, *, sbsip: Callable[[], SbsysHost] | None = None
    ) -> None:
        """Bind the resource to its transports.

        Args:
            transport: The web API's transport.
            sbsip: Returns the SBSIP gateway host, for creating persons. A
                callable, so the host is only required when it is used.
        """
        super().__init__(transport)
        self._sbsip = sbsip

    def hent_person(self, cpr: str) -> Part:
        """Look up a citizen by CPR number.

        Args:
            cpr: CPR number, with or without a hyphen.

        Returns:
            The first matching party.

        Raises:
            SbsysValidationError: If the CPR number is malformed.
            SbsysNotFoundError: If SBSYS knows no such citizen. The search
                endpoint answers ``200`` with an empty result, which is
                translated here so callers get one consistent failure mode.
        """
        body = {"CprNummer": normaliser_cpr(cpr)}
        rows = self._t.json("POST", "/api/person/search", json=body, retry=True)
        if not rows:
            raise SbsysNotFoundError(404, "POST", "/api/person/search", "Citizen not found")
        return Part.model_validate(rows[0] if isinstance(rows, list) else rows)

    def hent_firma(self, cvr: str) -> Part:
        """Look up a company by CVR number.

        Args:
            cvr: CVR number.

        Returns:
            The first matching party.

        Raises:
            SbsysNotFoundError: If SBSYS knows no such company.
        """
        rows = self._t.json("POST", "/api/firma/search", json={"CvrNummer": cvr}, retry=True)
        if not rows:
            raise SbsysNotFoundError(404, "POST", "/api/firma/search", "Company not found")
        return Part.model_validate(rows[0] if isinstance(rows, list) else rows)

    def find_person(self, cpr: str) -> Part | None:
        """Look up a citizen by CPR number, or get ``None``.

        Like :meth:`hent_person`, but "not in SBSYS" is an answer rather than
        an error — which is what you want before deciding to create the
        person with :meth:`opret_person_via_sbsip`.

        Args:
            cpr: CPR number, with or without a hyphen.

        Returns:
            The first matching party, or ``None``.

        Raises:
            SbsysValidationError: If the CPR number is malformed.
        """
        body = {"CprNummer": normaliser_cpr(cpr)}
        data = self._t.json("POST", "/api/person/search", json=body, retry=True, accept=(404,))
        rows = raekker(data)
        return Part.model_validate(rows[0]) if rows else None

    def find_firma(self, cvr: str) -> Part | None:
        """Look up a company by CVR number, or get ``None``.

        Args:
            cvr: CVR number.

        Returns:
            The first matching party, or ``None``.
        """
        body = {"CvrNummer": cvr.strip()}
        data = self._t.json("POST", "/api/firma/search", json=body, retry=True, accept=(404,))
        rows = raekker(data)
        return Part.model_validate(rows[0]) if rows else None

    def opret_person_via_sbsip(self, cpr: str, *, afsender: str) -> OprettetPerson:
        """Create a citizen in SBSYS from the CPR register, or refresh one.

        This is what the SBSYS client's "Opret og tilknyt part" does: the
        SBSIP gateway fetches the person from the Serviceplatform and creates
        or updates them in SBSYS. Repeating the call updates rather than
        duplicates, so it is safe to retry.

        Use this, not ``POST /api/person``: that creates a person called
        "Unavngivet" with no data from the register. And sending a CPR number
        in a case's ``PrimaryPart`` gives ``404 partID:'0'``.

        Requires ``SBSYS_SBSIP_BASE_URL``. The gateway takes the same token as
        the web API.

        Two things to handle:

        * The person may have been given a **new CPR number**. SBSYS then has
          them under the new one; :attr:`OprettetPerson.cpr_skiftet` says so,
          and :attr:`OprettetPerson.cpr_nummer` is the number to use from now
          on.
        * Two workers creating the same person at the same moment can both
          get here. Serialise per person in your own code if you run in
          parallel, and look the person up again once you hold the lock.

        Args:
            cpr: CPR number, with or without a hyphen.
            afsender: ``externalSourceName``: names your system in SBSYS' and
                the Serviceplatform's logs.

        Returns:
            The person's party id and current CPR number.

        Raises:
            SbsysValidationError: If the CPR number is malformed, or no SBSIP
                host is configured.
            SbsysNotFoundError: If the Serviceplatform does not know the CPR
                number (gateway ``404``).
            SbsysAPIError: If the gateway rejects the number's format
                (``406``), or answers without a usable person.
        """
        normaliseret = normaliser_cpr(cpr)
        if self._sbsip is None:
            raise SbsysValidationError("SBSYS_SBSIP_BASE_URL is not set")
        sti = "/resources/person/sbsys"
        svar = self._sbsip().response(
            "PUT",
            sti,
            json={"cpr": normaliseret, "externalSourceName": afsender, "createIfNotExists": True},
            accept=(404, 406),
        )
        request_id = svar.request.headers.get("X-Correlation-Id")
        if svar.status_code == 404:
            raise SbsysNotFoundError(
                404, "PUT", sti, "CPR number not known to the Serviceplatform", request_id
            )
        if svar.status_code == 406:
            raise SbsysAPIError(
                406, "PUT", sti, "SBSIP rejected the CPR number's format", request_id
            )

        # The gateway answers with a LIST holding the person (production
        # 11-12-2026), not an object.
        data = svar.json() if svar.content else None
        person = next(iter(raekker(data)), None) if isinstance(data, list) else data
        nyt = foerste(person, "CprNummer", "cprNummer", "Cpr", "cpr")
        gaeldende = normaliseret
        if nyt and cifre(str(nyt)) != cifre(normaliseret):
            gaeldende = normaliser_cpr(cifre(str(nyt)))
        part_id = foerste(person, "Id", "id", "PartId", "partId", "ID")
        if part_id is None:
            # No id in the answer, but the person now exists: look them up
            # under the number SBSYS has them by.
            fundet = self.find_person(gaeldende)
            if fundet is None:
                raise SbsysAPIError(
                    200, "PUT", sti, "SBSIP answered, but the person is not in SBSYS", request_id
                )
            part_id = fundet.id
        return OprettetPerson(
            part_id=int(part_id), cpr_nummer=gaeldende, cpr_skiftet=gaeldende != normaliseret
        )
