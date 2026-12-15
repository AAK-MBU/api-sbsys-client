# src/sbsys/models/part.py
"""Parties: the people and companies attached to a case."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from pydantic import AliasChoices, Field

from sbsys.models._base import SbsysModel


class PartType(StrEnum):
    """The kind of party, as SBSYS names it in request payloads."""

    PERSON = "Person"
    """A citizen, identified by CPR number."""

    FIRMA = "Firma"
    """A company, identified by CVR number."""


class Part(SbsysModel):
    """A person or company known to SBSYS.

    The same model covers both kinds, because SBSYS returns them from
    different endpoints with largely the same shape. Which identifier is
    populated tells the two apart.

    Attributes:
        id: SBSYS' internal party id. This, not the CPR or CVR number, is what
            case creation and party endpoints expect. Party endpoints send it
            as ``Id``; a case's ``PrimaryPart`` sends it as ``PartId``.
        navn: Display name.
        cpr_nummer: CPR number in ``DDMMYY-NNNN`` format, for persons.
        cvr_nummer: CVR number, for companies.
        adresse: Address as a single formatted string.
        part_type: Whether SBSYS considers this a person or a company.
    """

    id: int = Field(alias="Id", validation_alias=AliasChoices("Id", "PartId"))
    navn: str | None = None
    # Party endpoints spell it ``CPRnummer``, the person/company endpoints
    # ``CprNummer``.
    cpr_nummer: str | None = Field(
        default=None,
        alias="CPRnummer",
        validation_alias=AliasChoices("CPRnummer", "CprNummer"),
    )
    cvr_nummer: str | None = Field(
        default=None,
        alias="CVRnummer",
        validation_alias=AliasChoices("CVRnummer", "CvrNummer"),
    )
    adresse: str | None = None
    part_type: PartType | None = None


@dataclass(frozen=True)
class OprettetPerson:
    """A person created or refreshed in SBSYS through the SBSIP gateway.

    Attributes:
        part_id: SBSYS' party id for the person.
        cpr_nummer: The CPR number SBSYS now has the person under, as
            ``DDMMYY-NNNN``.
        cpr_skiftet: ``True`` when that differs from the number asked for:
            the person has been given a new CPR number, and the old one in
            your source system is out of date. SBSYS itself moves cases over
            to the new number; use it from now on.
    """

    part_id: int
    cpr_nummer: str
    cpr_skiftet: bool = False
