# src/sbsys/resources/kladder.py
"""Drafts: documents on a case that are not (yet) journalised."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sbsys._transport.pagination import DEFAULT_PAGE_SIZE, paginate
from sbsys.models.dokument import Registrering
from sbsys.resources._base import Resource, multipart_fil


class Kladder(Resource):
    """Draft operations. Reached as ``client.kladder``.

    A document on an SBSYS case is either journalised or a draft, and the two
    are created by different endpoints with different bodies. Drafts and
    journalised documents are numbered separately: draft 185 and document 185
    are two different things.
    """

    def opret(
        self,
        sags_id: int,
        fil: Path | str | bytes,
        *,
        navn: str,
        filnavn: str | None = None,
        mime: str | None = None,
        beskrivelse: str | None = None,
        emne: str | None = None,
    ) -> Registrering:
        """Create a draft on a case, metadata and file in one request.

        Unlike journalising, the draft's file name and extension are fields
        of their own (``Filnavn``, ``Filendelse``). Without the extension,
        SBSYS does not know which program opens the draft, and it is useless
        to the caseworker — so it is always derived from the file name.

        Never retried, to avoid a duplicate draft.

        Args:
            sags_id: Internal case id.
            fil: Path to the file, or its bytes.
            navn: Draft title.
            filnavn: File name, with extension. Required with bytes; defaults
                to the path's name.
            mime: Content type of the file.
            beskrivelse: Description.
            emne: Subject.

        Returns:
            The registration. :attr:`Registrering.id` is the draft's
            registration id, which ``GET /api/kladde/{id}`` and
            :meth:`tilknyt_delforloeb` take; :attr:`Registrering.kladde_id`
            is not.

        Raises:
            SbsysValidationError: If bytes are given without a file name.
            SbsysAPIError: If SBSYS rejects the draft.
            OSError: If the file cannot be read.
        """
        fil_navn, indhold, type_ = multipart_fil(fil, filnavn, mime)
        _, punktum, endelse = fil_navn.rpartition(".")
        metadata: dict[str, Any] = {"SagID": sags_id, "Navn": navn, "Filnavn": fil_navn}
        if punktum and endelse:
            metadata["Filendelse"] = endelse.lower()
        if beskrivelse is not None:
            metadata["Beskrivelse"] = beskrivelse
        if emne is not None:
            metadata["Emne"] = emne
        data = self._t.json(
            "POST",
            "/api/kladde",
            files={"file": (fil_navn, indhold, type_)},
            data={"json": json.dumps(metadata, ensure_ascii=False)},
            retry=False,
        )
        return Registrering.model_validate(data)

    def soeg(
        self,
        kriterier: dict[str, Any] | None = None,
        *,
        max_antal: int | None = None,
        side_stoerrelse: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]:
        """Search for drafts.

        Criteria are passed to ``/api/kladde/search`` unchanged. Results come
        back as SBSYS sent them.

        Args:
            kriterier: Search body as SBSYS expects it, without paging fields.
            max_antal: Stop after this many drafts. ``None`` means no limit.
            side_stoerrelse: Drafts fetched per request.

        Yields:
            Matching drafts.
        """
        body = dict(kriterier or {})

        def fetch(side: int, stoerrelse: int) -> dict[str, Any]:
            """Fetch one page.

            Args:
                side: One-based page number.
                stoerrelse: Rows to request.

            Returns:
                The response, or an empty result set.
            """
            payload = {**body, "PageNumber": side, "PageSize": stoerrelse}
            result = self._t.json("POST", "/api/kladde/search", json=payload, retry=True)
            if isinstance(result, list):
                return {"Results": result}
            return result if isinstance(result, dict) else {"Results": []}

        return paginate(fetch, dict, page_size=side_stoerrelse, max_items=max_antal)

    def tilknyt_delforloeb(self, delforloeb_id: int, kladde_id: int) -> None:
        """Place a draft in a delforløb on its case.

        Drafts cannot be created straight into a delforløb, unlike
        journalised documents; create the draft on the case first, then link
        it here.

        Args:
            delforloeb_id: Delforløb id, from ``client.sager.hent_delforloeb()``.
            kladde_id: The draft's *registration* id, :attr:`Registrering.id`.
        """
        self._t.request(
            "POST",
            f"/api/delforloeb/{delforloeb_id}/kladde",
            json={"KladdeRegistreringId": kladde_id},
            retry=False,
        )
