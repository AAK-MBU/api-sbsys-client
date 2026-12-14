# src/sbsys/resources/dokumenter.py
"""Documents: lookup, download and upload."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sbsys.errors import SbsysAPIError, SbsysEncryptedMailError, error_for_status
from sbsys.models.dokument import Dokument, Registrering
from sbsys.resources._base import Resource, multipart_fil, tidspunkt


class Dokumenter(Resource):
    """Document operations. Reached as ``client.dokumenter``.

    Note the distinction between a document and a file: a document is a
    container that may hold several files, and downloads address a file id,
    not a document id.
    """

    def hent(self, dokument_id: int) -> Dokument:
        """Fetch a document and its file metadata.

        Args:
            dokument_id: Document id.

        Returns:
            The document, including the list of files. File contents are not
            included — use :meth:`download` for those.

        Raises:
            SbsysNotFoundError: If no document has that id.
        """
        return Dokument.model_validate(self._t.json("GET", f"/api/dokument/{dokument_id}"))

    def hent_paa_sag(self, sags_id: int) -> list[Dokument]:
        """List the documents on a case.

        Args:
            sags_id: Internal case id.

        Returns:
            Every document on the case, or an empty list if it has none. This
            endpoint is not paged, so a case with very many documents returns
            them all in one response.
        """
        data = self._t.json("GET", f"/api/sag/{sags_id}/dokumenter")
        rows = data.get("Results", data) if isinstance(data, dict) else data
        return [Dokument.model_validate(r) for r in rows or []]

    def download(self, fil_id: int) -> Iterator[bytes]:
        """Stream the contents of a file.

        The file is never held in memory in full, so this is safe for large
        attachments. Consume the iterator before doing anything else — the
        connection stays open until it is exhausted.

        Args:
            fil_id: File id, taken from ``Dokument.filer``. Not a document id.

        Yields:
            Chunks of the file, in order.

        Raises:
            SbsysNotFoundError: If no file has that id.
            SbsysAPIError: On any other unsuccessful status.
        """
        with self._t.stream("GET", f"/api/fil/{fil_id}") as response:
            if not response.is_success:
                response.read()
                raise error_for_status(
                    response.status_code, "GET", f"/api/fil/{fil_id}", response.text
                )
            yield from response.iter_bytes()

    def download_til(self, fil_id: int, sti: Path | str) -> Path:
        """Download a file straight to disk.

        Args:
            fil_id: File id.
            sti: Destination path. Overwritten if it exists. The parent
                directory must already exist.

        Returns:
            The path written to.

        Raises:
            SbsysNotFoundError: If no file has that id.
            OSError: If the destination cannot be written.
        """
        sti = Path(sti)
        with sti.open("wb") as fh:
            for chunk in self.download(fil_id):
                fh.write(chunk)
        return sti

    def upload(self, sags_id: int, sti: Path | str, *, navn: str | None = None) -> Dokument:
        """Upload a file to a case, journalising it as a new document.

        Never retried: a replayed upload would leave duplicate documents on
        the case.

        Args:
            sags_id: Internal case id.
            sti: Path to the file to upload.
            navn: Document name in SBSYS. Defaults to the file name on disk.

        Returns:
            The created document.

        Raises:
            SbsysAPIError: If SBSYS rejects the upload, e.g. on a blocked file
                type or a size limit.
            OSError: If the file cannot be read.
        """
        sti = Path(sti)
        metadata = {"SagID": sags_id, "DokumentNavn": navn or sti.name}
        with sti.open("rb") as fh:
            data = self._t.json(
                "POST",
                "/api/dokument/journaliser",
                files={"file": (sti.name, fh)},
                data={"json": json.dumps(metadata)},
                retry=False,
            )
        return Dokument.model_validate(data)

    def journaliser(
        self,
        sags_id: int,
        fil: Path | str | bytes,
        *,
        navn: str,
        filnavn: str | None = None,
        mime: str | None = None,
        dokumentart_id: int | None = None,
        registreringsdato: date | datetime | str | None = None,
        registreret_af_id: int | None = None,
        delforloeb_id: int | None = None,
        ekstra: dict[str, Any] | None = None,
    ) -> Registrering:
        """Journalise a file on a case, metadata and file in one request.

        SBSYS has no separate "create document" and "upload file" calls: the
        metadata goes as a JSON string in the form field ``json`` and the
        file in ``file``, together. That also means an upload that fails
        leaves no empty document behind.

        Journalising is not a technicality. It changes the document's status
        on the case and cannot be undone. For a document that is still being
        worked on, create a draft with ``client.kladder.opret`` instead.

        Never retried: a replay would leave the document on the case twice.

        Args:
            sags_id: Internal case id.
            fil: Path to the file, or its bytes.
            navn: Document title in SBSYS (``DokumentNavn``).
            filnavn: File name, with extension. Required with bytes; defaults
                to the path's name. This is the name the caseworker sees.
            mime: Content type of the file.
            dokumentart_id: Document type, from ``client.opslag.dokumentarter()``.
            registreringsdato: The document's own date. The model has only
                this one date field.
            registreret_af_id: SBSYS user id to register the document as.
            delforloeb_id: Journalise straight into this delforløb, from
                ``client.sager.hent_delforloeb()``.
            ekstra: More metadata fields, by SBSYS' own names, for anything
                not covered here. Given values win over the arguments.

        Returns:
            The registration. Keep :attr:`Registrering.id`; see the model for
            why the other ids are not the ones you want.

        Raises:
            SbsysEncryptedMailError: If the file is an encrypted e-mail, which
                SBSYS will not journalise.
            SbsysValidationError: If bytes are given without a file name.
            SbsysAPIError: If SBSYS rejects the upload, e.g. on a blocked file
                type or a size limit.
            OSError: If the file cannot be read.
        """
        metadata: dict[str, Any] = {"SagID": sags_id, "DokumentNavn": navn}
        if dokumentart_id is not None:
            metadata["DokumentArt"] = {"Id": dokumentart_id}
        if registreringsdato is not None:
            metadata["RegistreringsDato"] = tidspunkt(registreringsdato)
        if registreret_af_id is not None:
            metadata["RegistreretAfID"] = registreret_af_id
        metadata.update(ekstra or {})
        sti = "/api/dokument/journaliser"
        if delforloeb_id is not None:
            sti = f"{sti}/{delforloeb_id}"
        try:
            data = self._t.json(
                "POST",
                sti,
                files={"file": multipart_fil(fil, filnavn, mime)},
                data={"json": json.dumps(metadata, ensure_ascii=False)},
                retry=False,
            )
        except SbsysAPIError as exc:
            if exc.status_code == 400 and "krypteret mail" in (exc.body or "").lower():
                raise SbsysEncryptedMailError(
                    exc.status_code, exc.method, exc.url, exc.body, exc.request_id
                ) from exc
            raise
        return Registrering.model_validate(data)
