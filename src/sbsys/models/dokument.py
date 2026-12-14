# src/sbsys/models/dokument.py
"""Documents and their files."""

from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, Field

from sbsys.models._base import SbsysModel


class Fil(SbsysModel):
    """A single file belonging to a document.

    Attributes:
        id: File id, which is what the download endpoint takes — not the
            document id.
        navn: File name as shown in SBSYS.
        filendelse: File extension, without a leading dot.
        stoerrelse: Size in bytes.
    """

    id: int
    navn: str | None = None
    filendelse: str | None = Field(default=None, alias="Filendelse")
    stoerrelse: int | None = Field(default=None, alias="Size")


class Dokument(SbsysModel):
    """A document on a case.

    A document is a container: the bytes live in :attr:`filer`. A document
    with several files is normal, so do not assume there is exactly one.

    Attributes:
        id: Document id.
        navn: Document title.
        sags_id: Id of the case the document belongs to.
        dokument_dato: The document's own date, which need not match when it
            was uploaded.
        filer: The files attached to this document.
    """

    id: int
    navn: str | None = None
    sags_id: int | None = Field(default=None, alias="SagID")
    dokument_dato: datetime | None = Field(default=None, alias="DokumentDato")
    filer: list[Fil] = Field(default_factory=list, alias="Filer")


class Registrering(SbsysModel):
    """What SBSYS answers when a document is journalised or a draft created.

    A document or draft on a case has **two** ids, and only one of them is
    useful. :attr:`id` is the *registration* — the document's presence on
    this case — and it is what ``GET``, ``PUT``, ``DELETE``, archiving,
    journalising and delforløb links all take. The underlying object's own id
    (:attr:`dokument_id`, :attr:`kladde_id`) looks just as plausible and is
    accepted by almost nothing: ``GET /api/kladde/{KladdeID}`` answers ``404``.

    Drafts and journalised documents are numbered separately, so draft 185
    and document 185 are different things. Store which kind you created
    alongside the id.

    Attributes:
        id: Registration id. Use this one.
        dokument_id: The journalised document's own id. Final deletion of a
            document takes it; little else does.
        kladde_id: The draft's own id.
    """

    id: int = Field(validation_alias=AliasChoices("Id", "ID", "id"))
    dokument_id: int | None = Field(default=None, alias="DokumentID")
    kladde_id: int | None = Field(default=None, alias="KladdeID")
