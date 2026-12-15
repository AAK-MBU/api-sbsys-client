# src/sbsys/models/sag.py
"""Cases, and the lookup types that hang off them."""

from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, Field

from sbsys.models._base import SbsysModel
from sbsys.models.part import Part


class Sagsstatus(SbsysModel):
    """A case status, as configured in the SBSYS installation.

    Statuses are per-installation configuration rather than a fixed list, so
    look up the id you need instead of hard-coding one.

    Attributes:
        id: Status id, used when updating a case.
        navn: Display name.
    """

    id: int
    navn: str | None = None


class Sagsbehandler(SbsysModel):
    """A caseworker.

    Attributes:
        id: SBSYS user id, required when creating or reassigning a case.
        navn: Full name.
        initialer: Short login initials, which is usually what a human knows.
            The user search and a case's ``Behandler`` return this as
            ``LogonId``. Compare logins with ``normaliser_logon``.
        uuid: The user's UUID, when the endpoint includes it.
        er_aktiv: Whether the user is active, when the endpoint includes it.
    """

    id: int
    navn: str | None = None
    initialer: str | None = Field(
        default=None, validation_alias=AliasChoices("Initialer", "LogonId")
    )
    uuid: str | None = None
    er_aktiv: bool | None = None


class Ansaettelsessted(SbsysModel):
    """An employment unit (ansættelsessted): the organisational unit that owns a case.

    Attributes:
        id: Unit id, e.g. for ``opret_fra_skabelon(ansaettelsessted_id=...)``.
        uuid: The unit's UUID.
        navn: Display name, e.g. the school's name.
    """

    id: int
    uuid: str | None = None
    navn: str | None = None


class Sag(SbsysModel):
    """A case.

    Attributes:
        id: Internal case id, used by every other endpoint.
        nummer: Human-readable case number, e.g. ``27.00.00-G01-1-24``.
        titel: Case title as returned by the read endpoints.
        sags_titel: Case title as returned by search and creation endpoints.
            Prefer :attr:`visningstitel` over either of these.
        sagsstatus: Current status, when the endpoint includes it.
        sagsbehandler: Assigned caseworker, when the endpoint includes it.
            The read and search endpoints call it ``Behandler``.
        ansaettelsessted: The unit that owns the case, when the endpoint
            includes it.
        primaer_part: The citizen or company the case is about.
        oprettet_dato: Case date, i.e. when the case was created.
        sidst_aendret: Timestamp of the most recent change.
        kommentar: The case's free-text comment.
    """

    id: int
    nummer: str | None = None
    titel: str | None = Field(default=None, alias="Titel")
    sags_titel: str | None = Field(default=None, alias="SagsTitel")
    sagsstatus: Sagsstatus | None = None
    sagsbehandler: Sagsbehandler | None = Field(
        default=None,
        alias="Sagsbehandler",
        validation_alias=AliasChoices("Sagsbehandler", "Behandler"),
    )
    ansaettelsessted: Ansaettelsessted | None = None
    primaer_part: Part | None = Field(default=None, alias="PrimaryPart")
    oprettet_dato: datetime | None = Field(default=None, alias="SagsDato")
    sidst_aendret: datetime | None = Field(default=None, alias="SidstAendret")
    kommentar: str | None = Field(default=None, alias="Kommentar")

    @property
    def visningstitel(self) -> str:
        """The case title, whichever field SBSYS put it in.

        SBSYS returns the title as ``Titel`` from some endpoints and
        ``SagsTitel`` from others. Use this instead of picking one.

        Returns:
            The title, or an empty string if neither field was populated.
        """
        return self.titel or self.sags_titel or ""


class Delforloeb(SbsysModel):
    """A sub-process (delforløb) on a case: a named section documents go in.

    Attributes:
        id: Delforløb id, used when journalising into it or linking a draft.
        titel: Display title, e.g. ``"Pædagogiske tiltag"``.
    """

    id: int = Field(validation_alias=AliasChoices("ID", "Id", "id"))
    titel: str | None = Field(default=None, alias="Titel")
