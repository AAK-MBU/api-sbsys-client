# src/sbsys/testing/fake.py
"""An in-memory fake, so consuming projects can be tested without SBSYS."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sbsys.errors import (
    SbsysEncryptedMailError,
    SbsysNotFoundError,
    SbsysValidationError,
)
from sbsys.models.bruger import BrugerInformation
from sbsys.models.dokument import Registrering
from sbsys.models.indsats import ENHEDSTYPER, Indsats, KatalogSti, Tilbudsfelt
from sbsys.models.journalnotat import Journalnotat
from sbsys.models.part import OprettetPerson, Part, PartType
from sbsys.models.sag import Delforloeb, Sag, Sagsbehandler
from sbsys.resources._base import cifre, normaliser_cpr, normaliser_logon
from sbsys.resources.bu.tilbudsfelter import Tilbudsfelter


class _FakeSager:
    """Stand-in for :class:`~sbsys.resources.sager.Sager`, backed by a dict."""

    def __init__(self, sager: dict[int, dict[str, Any]]) -> None:
        """Seed the fake with cases.

        Args:
            sager: Cases keyed by id, each value shaped like an SBSYS
                response, e.g. ``{"Id": 1, "SagsTitel": "Test"}``.
        """
        self._sager = sager
        self._naeste_id = max(sager, default=0) + 1
        self.oprettede: list[dict[str, Any]] = []
        """Cases created through this fake, in order. Assert against it."""
        self.oprettelser: list[dict[str, Any]] = []
        """Every argument each creation was called with, in order."""
        self.statusser: list[tuple[int, int, str | None]] = []
        """Statuses set, as ``(sags_id, status_id, kommentar)``."""
        self.adgangslister: dict[int, dict[str, Any]] = {}
        """Access lists by case id. Seed or inspect directly."""
        self.delforloeb: dict[int, list[dict[str, Any]]] = {}
        """Delforløb by case id, shaped like SBSYS' answer. Seed directly."""

    def hent(self, sags_id: int) -> Sag:
        """Fetch a seeded case.

        Args:
            sags_id: Case id.

        Returns:
            The case.

        Raises:
            SbsysNotFoundError: If no case was seeded with that id — the same
                error the real client raises.
        """
        if sags_id not in self._sager:
            raise SbsysNotFoundError(404, "GET", f"/api/sag/{sags_id}", "Case not found")
        return Sag.model_validate(self._sager[sags_id])

    def soeg(self, kriterier: dict[str, Any] | None = None, **_: Any) -> Iterator[Sag]:
        """Yield every seeded case.

        Criteria are ignored: filtering would mean reimplementing SBSYS' search
        semantics, and a test that depends on those is testing the wrong thing.
        Seed only the cases the test needs.

        Args:
            kriterier: Ignored, accepted for signature compatibility.
            **_: Ignored.

        Yields:
            Every seeded case.
        """
        for row in self._sager.values():
            yield Sag.model_validate(row)

    def opret_fra_skabelon(
        self,
        *,
        titel: str,
        skabelon_id: int,
        sagsbehandler_id: int,
        part_id: int | None = None,
        part_type: PartType = PartType.PERSON,
        **ekstra: Any,
    ) -> Sag:
        """Create a case in memory and record it on :attr:`oprettede`.

        Template, caseworker and party ids are not validated.

        Args:
            titel: Case title.
            skabelon_id: Template id. Recorded but not checked.
            sagsbehandler_id: Caseworker id. Recorded but not checked.
            part_id: Party id. Recorded but not checked.
            part_type: Whether the party is a person or a company.
            **ekstra: The real client's other optional arguments. Recorded on
                :attr:`oprettelser`.

        Returns:
            The created case, with a generated id.

        Raises:
            SbsysValidationError: If the title is blank, as the real client.
        """
        if not titel.strip():
            raise SbsysValidationError("Case title must not be blank")
        self.oprettelser.append(
            {
                "titel": titel,
                "skabelon_id": skabelon_id,
                "sagsbehandler_id": sagsbehandler_id,
                "part_id": part_id,
                "part_type": part_type,
                **ekstra,
            }
        )
        row = {"Id": self._naeste_id, "SagsTitel": titel, "Nummer": f"FAKE-{self._naeste_id}"}
        self._sager[self._naeste_id] = row
        self.oprettede.append(row)
        self._naeste_id += 1
        return Sag.model_validate(row)

    def soeg_paa_cpr(self, cpr: str, **_: Any) -> Iterator[Sag]:
        """Yield the seeded cases whose primary party has this CPR number.

        Args:
            cpr: CPR number, with or without a hyphen.
            **_: Ignored, e.g. ``skabelon_ider``.

        Yields:
            Matching cases.
        """
        soegt = cifre(normaliser_cpr(cpr))
        for row in self._sager.values():
            part = row.get("PrimaryPart") or {}
            nummer = part.get("CPRnummer") or part.get("CprNummer") or ""
            if cifre(str(nummer)) == soegt:
                yield Sag.model_validate(row)

    def saet_status(self, sags_id: int, status_id: int, kommentar: str | None = None) -> None:
        """Record a status change on :attr:`statusser`.

        Args:
            sags_id: Case id.
            status_id: Status id.
            kommentar: Reason.

        Raises:
            SbsysNotFoundError: If the case was not seeded or created.
        """
        self.hent(sags_id)
        self.statusser.append((sags_id, status_id, kommentar))

    def saet_kommentar(self, sags_id: int, kommentar: str) -> bool:
        """Set the comment on the stored case.

        Args:
            sags_id: Case id.
            kommentar: The comment.

        Returns:
            Whether it changed, ignoring whitespace — as the real client.

        Raises:
            SbsysNotFoundError: If the case was not seeded or created.
        """
        self.hent(sags_id)
        row = self._sager[sags_id]
        if " ".join(str(row.get("Kommentar") or "").split()) == " ".join(kommentar.split()):
            return False
        row["Kommentar"] = kommentar
        return True

    def hent_adgangsliste(self, sags_id: int) -> dict[str, Any]:
        """Return the case's access list, empty unless seeded.

        Args:
            sags_id: Case id.

        Returns:
            A copy of the list.
        """
        liste = self.adgangslister.setdefault(sags_id, {"Brugere": [], "Sikkerhedsgrupper": []})
        return {k: list(v) if isinstance(v, list) else v for k, v in liste.items()}

    def opdater_adgangsliste(self, sags_id: int, adgangsliste: dict[str, Any]) -> None:
        """Replace the case's access list, like the real ``PUT``.

        Args:
            sags_id: Case id.
            adgangsliste: The complete list.
        """
        self.adgangslister[sags_id] = adgangsliste

    def tilfoej_til_adgangsliste(self, sags_id: int, bruger_ider: list[int]) -> list[int]:
        """Add users to the case's access list, as the real client does.

        Args:
            sags_id: Case id.
            bruger_ider: User ids.

        Returns:
            The ids that were added.
        """
        liste = self.hent_adgangsliste(sags_id)
        findes = {int(b["Id"]) for b in liste["Brugere"]}
        nye = [i for i in dict.fromkeys(int(b) for b in bruger_ider) if i not in findes]
        if nye:
            liste["Brugere"] += [{"Id": i} for i in nye]
            self.opdater_adgangsliste(sags_id, liste)
        return nye

    def hent_delforloeb(self, sags_id: int) -> list[Delforloeb]:
        """Return the seeded delforløb.

        Args:
            sags_id: Case id.

        Returns:
            The delforløb, or an empty list.
        """
        return [Delforloeb.model_validate(d) for d in self.delforloeb.get(sags_id, [])]


class _FakeParter:
    """Stand-in for the party resource, backed by seeded persons."""

    def __init__(self, personer: dict[str, dict[str, Any]], nye_cpr: dict[str, str]) -> None:
        """Seed the fake.

        Args:
            personer: Persons by CPR number, shaped like SBSYS' answer.
            nye_cpr: Old CPR → new CPR, to simulate a person who has been
                given a new number when created through SBSIP.
        """
        self._personer = {cifre(k): v for k, v in personer.items()}
        self._nye = {cifre(k): cifre(v) for k, v in nye_cpr.items()}
        self._naeste_id = 1 + max((int(p.get("Id", 0)) for p in personer.values()), default=0)
        self.oprettede_via_sbsip: list[str] = []
        """CPR numbers created through SBSIP, as given. Assert against it."""

    def find_person(self, cpr: str) -> Part | None:
        """Return the seeded person, or ``None``.

        Args:
            cpr: CPR number.

        Returns:
            The person, or ``None``.
        """
        row = self._personer.get(cifre(normaliser_cpr(cpr)))
        return Part.model_validate(row) if row else None

    def hent_person(self, cpr: str) -> Part:
        """Return the seeded person.

        Args:
            cpr: CPR number.

        Returns:
            The person.

        Raises:
            SbsysNotFoundError: If not seeded.
        """
        person = self.find_person(cpr)
        if person is None:
            raise SbsysNotFoundError(404, "POST", "/api/person/search", "Citizen not found")
        return person

    def find_firma(self, cvr: str) -> Part | None:
        """Return ``None``: companies are not seeded.

        Args:
            cvr: CVR number.

        Returns:
            Always ``None``.
        """
        return None

    def opret_person_via_sbsip(self, cpr: str, *, afsender: str) -> OprettetPerson:
        """Create the person in memory, or return the existing one.

        Args:
            cpr: CPR number.
            afsender: Ignored.

        Returns:
            The person, under a new CPR number if one was seeded in ``nye_cpr``.
        """
        gammel = cifre(normaliser_cpr(cpr))
        ny = self._nye.get(gammel, gammel)
        self.oprettede_via_sbsip.append(cpr)
        if ny not in self._personer:
            self._personer[ny] = {"Id": self._naeste_id, "CprNummer": normaliser_cpr(ny)}
            self._naeste_id += 1
        self._personer.setdefault(gammel, self._personer[ny])
        return OprettetPerson(
            part_id=int(self._personer[ny]["Id"]),
            cpr_nummer=normaliser_cpr(ny),
            cpr_skiftet=ny != gammel,
        )


@dataclass
class Upload:
    """One file sent through the fake's documents or drafts.

    Attributes:
        sags_id: Case id.
        navn: Title.
        filnavn: File name.
        indhold: The bytes.
        metadata: Every other argument given.
        id: The registration id the fake answered with.
    """

    sags_id: int
    navn: str
    filnavn: str
    indhold: bytes
    metadata: dict[str, Any] = field(default_factory=dict)
    id: int = 0


def _laes(fil: Path | str | bytes, filnavn: str | None) -> tuple[str, bytes]:
    """Read an upload the way the real client does.

    Args:
        fil: Path or bytes.
        filnavn: File name; required with bytes.

    Returns:
        The file name and the bytes.

    Raises:
        SbsysValidationError: If bytes come without a file name.
    """
    if isinstance(fil, bytes):
        if not filnavn:
            raise SbsysValidationError("A file name is required when uploading bytes")
        return filnavn, fil
    return filnavn or Path(fil).name, Path(fil).read_bytes()


class _FakeDokumenter:
    """Stand-in for journalising, recording each file."""

    def __init__(self, krypterede: set[str]) -> None:
        """Start with nothing journalised.

        Args:
            krypterede: File names to refuse as encrypted e-mails.
        """
        self._krypterede = krypterede
        self.journaliserede: list[Upload] = []
        """Files journalised, in order. Assert against it."""

    def journaliser(
        self,
        sags_id: int,
        fil: Path | str | bytes,
        *,
        navn: str,
        filnavn: str | None = None,
        **metadata: Any,
    ) -> Registrering:
        """Record a journalised file.

        Args:
            sags_id: Case id.
            fil: Path or bytes.
            navn: Title.
            filnavn: File name.
            **metadata: The real method's other arguments.

        Returns:
            A registration with a generated id.

        Raises:
            SbsysEncryptedMailError: If the file name was seeded as encrypted.
        """
        fil_navn, indhold = _laes(fil, filnavn)
        if fil_navn in self._krypterede:
            raise SbsysEncryptedMailError(
                400,
                "POST",
                "/api/dokument/journaliser",
                "En krypteret mail kan ikke journaliseres",
            )
        upload = Upload(sags_id, navn, fil_navn, indhold, metadata, len(self.journaliserede) + 1)
        self.journaliserede.append(upload)
        return Registrering(Id=upload.id, DokumentID=10_000 + upload.id)


class _FakeKladder:
    """Stand-in for drafts, recording each one and each delforløb link."""

    def __init__(self) -> None:
        """Start with no drafts."""
        self.oprettede: list[Upload] = []
        """Drafts created, in order."""
        self.tilknytninger: list[tuple[int, int]] = []
        """Delforløb links, as ``(delforloeb_id, kladde_id)``."""

    def opret(
        self,
        sags_id: int,
        fil: Path | str | bytes,
        *,
        navn: str,
        filnavn: str | None = None,
        **metadata: Any,
    ) -> Registrering:
        """Record a draft.

        Args:
            sags_id: Case id.
            fil: Path or bytes.
            navn: Title.
            filnavn: File name.
            **metadata: The real method's other arguments.

        Returns:
            A registration with a generated id.
        """
        fil_navn, indhold = _laes(fil, filnavn)
        upload = Upload(sags_id, navn, fil_navn, indhold, metadata, len(self.oprettede) + 1)
        self.oprettede.append(upload)
        return Registrering(ID=upload.id, KladdeID=20_000 + upload.id)

    def tilknyt_delforloeb(self, delforloeb_id: int, kladde_id: int) -> None:
        """Record a link.

        Args:
            delforloeb_id: Delforløb id.
            kladde_id: Draft registration id.
        """
        self.tilknytninger.append((delforloeb_id, kladde_id))


class _FakeOpslag:
    """Stand-in for lookups, backed by seeded users."""

    def __init__(
        self,
        brugere: dict[str, int],
        egen_bruger_id: int,
        sikkerhedsgrupper: dict[str, list[int]] | None = None,
    ) -> None:
        """Seed the fake.

        Args:
            brugere: User id by login.
            egen_bruger_id: The id :meth:`egen_bruger` answers with.
            sikkerhedsgrupper: Security group ids by login, for
                :meth:`brugerinformation`. Only seeded users are found.
        """
        self._brugere = {normaliser_logon(k): v for k, v in brugere.items()}
        self._egen = egen_bruger_id
        self._grupper = {normaliser_logon(k): list(v) for k, v in (sikkerhedsgrupper or {}).items()}

    def bruger_for_logon(self, logon: str) -> Sagsbehandler | None:
        """Return the seeded user, after normalising the login like the real client.

        Args:
            logon: A login.

        Returns:
            The user, or ``None``.
        """
        noegle = normaliser_logon(logon)
        bruger_id = self._brugere.get(noegle)
        return Sagsbehandler(Id=bruger_id, LogonId=noegle) if bruger_id is not None else None

    def brugerinformation(self, logon: str) -> BrugerInformation | None:
        """Return the seeded user with their seeded security groups.

        Args:
            logon: A login, normalised like the real client does.

        Returns:
            The user, or ``None`` if not seeded.
        """
        noegle = normaliser_logon(logon)
        bruger_id = self._brugere.get(noegle)
        if bruger_id is None:
            return None
        return BrugerInformation(
            Id=bruger_id,
            LogonId=noegle,
            ErAktiv=True,
            SikkerhedsgruppeIds=self._grupper.get(noegle, []),
        )

    def bruger_id_for_initialer(self, initialer: str) -> int:
        """Return the seeded user's id.

        Args:
            initialer: Login.

        Returns:
            The id.

        Raises:
            SbsysNotFoundError: If not seeded.
        """
        bruger = self.bruger_for_logon(initialer)
        if bruger is None:
            raise SbsysNotFoundError(404, "POST", "/api/bruger/search", f"No user: {initialer}")
        return bruger.id

    def egen_bruger(self) -> Sagsbehandler:
        """Return the account the fake client 'runs as'.

        Returns:
            The user.
        """
        return Sagsbehandler(Id=self._egen)

    def mig(self) -> Sagsbehandler:
        """Same as :meth:`egen_bruger`.

        Returns:
            The user.
        """
        return self.egen_bruger()


class _FakeIndsatser:
    """Stand-in for indsatser, kept in memory per case."""

    def __init__(self) -> None:
        """Start with no indsatser."""
        self.oprettede: list[dict[str, Any]] = []
        """Creation bodies, in the API's own field names. Assert against it."""

    def opret(
        self,
        sags_id: int,
        *,
        paragraf_id: int,
        foranstaltning_id: int,
        tilbud_id: int,
        periode_start: date | datetime | str,
        periode_slut: date | datetime | str | None = None,
        antal_enheder: int | None = None,
        enhedstype: str | None = None,
        felt_vaerdier: list[dict[str, Any]] | None = None,
        **ekstra: Any,
    ) -> Indsats:
        """Create an indsats in memory.

        Args:
            sags_id: Case id.
            paragraf_id: Legal basis.
            foranstaltning_id: Measure.
            tilbud_id: Offer.
            periode_start: First day.
            periode_slut: Last day.
            antal_enheder: Extent.
            enhedstype: Unit.
            felt_vaerdier: Tilbudsfelt values.
            **ekstra: Other arguments, recorded.

        Returns:
            The indsats, with a generated id.

        Raises:
            SbsysValidationError: On an extent without a valid unit, as the
                real client.
        """
        if antal_enheder is not None and enhedstype not in ENHEDSTYPER:
            raise SbsysValidationError("antal_enheder needs an enhedstype")
        body = {
            "id": len(self.oprettede) + 1,
            "sagId": sags_id,
            "paragrafId": paragraf_id,
            "foranstaltningId": foranstaltning_id,
            "tilbudId": tilbud_id,
            "startDato": _dag(periode_start),
            "slutDato": _dag(periode_slut),
            "antalEnheder": antal_enheder,
            "antalEnhederEnhedsType": enhedstype,
            "feltVaerdier": list(felt_vaerdier or []),
            **ekstra,
        }
        self.oprettede.append(body)
        return Indsats.model_validate(body)

    def hent_paa_sag(self, sags_id: int) -> list[Indsats]:
        """Return the case's indsatser.

        Args:
            sags_id: Case id.

        Returns:
            The indsatser.
        """
        return [Indsats.model_validate(b) for b in self.oprettede if b["sagId"] == sags_id]

    def find_ens(
        self,
        sags_id: int,
        *,
        tilbud_id: int,
        paragraf_id: int,
        periode_start: date | datetime | str,
        periode_slut: date | datetime | str | None = None,
    ) -> list[Indsats]:
        """Match on the natural key, as the real client.

        Args:
            sags_id: Case id.
            tilbud_id: Offer.
            paragraf_id: Legal basis.
            periode_start: First day.
            periode_slut: Last day.

        Returns:
            Matching indsatser.
        """
        return [
            i
            for i in self.hent_paa_sag(sags_id)
            if i.tilbud_id == tilbud_id
            and i.paragraf_id == paragraf_id
            and _dag(i.start) == _dag(periode_start)
            and (_dag(i.slut) or "") == (_dag(periode_slut) or "")
        ]


def _dag(vaerdi: date | datetime | str | None) -> str | None:
    """Format a period date as ``YYYY-MM-DD``.

    Args:
        vaerdi: The date.

    Returns:
        The text, or ``None``.
    """
    if vaerdi is None:
        return None
    return vaerdi[:10] if isinstance(vaerdi, str) else vaerdi.strftime("%Y-%m-%d")


class _FakeTilbudsfelter:
    """Stand-in for tilbudsfelter, backed by seeded fields and lists."""

    vaerdi = staticmethod(Tilbudsfelter.vaerdi)
    """The real value builder: it makes no calls, so there is nothing to fake."""

    def __init__(
        self, felter: dict[int, list[Tilbudsfelt]], muligheder: dict[int, list[dict[str, Any]]]
    ) -> None:
        """Seed the fake.

        Args:
            felter: Active fields by tilbud id.
            muligheder: Options by list id, shaped like the API's answer.
        """
        self._felter = felter
        self._muligheder = muligheder

    def felter(self, tilbud_id: int) -> list[Tilbudsfelt]:
        """Return the seeded fields.

        Args:
            tilbud_id: Offer.

        Returns:
            The fields.
        """
        return list(self._felter.get(tilbud_id, []))

    def felt(self, tilbud_id: int, navn: str) -> Tilbudsfelt | None:
        """Find a field by name, as the real client.

        Args:
            tilbud_id: Offer.
            navn: Field name.

        Returns:
            The only field with that name, or ``None``.
        """
        traef = [
            f
            for f in self.felter(tilbud_id)
            if f.navn.strip().casefold() == navn.strip().casefold()
        ]
        return traef[0] if len(traef) == 1 else None

    def muligheder(self, liste_id: int) -> list[dict[str, Any]]:
        """Return the seeded options.

        Args:
            liste_id: List id.

        Returns:
            The options.
        """
        return list(self._muligheder.get(liste_id, []))

    def find_mulighed(self, liste_id: int, tekst: str) -> dict[str, Any] | None:
        """Find an option by text, preferring an active one, as the real client.

        Args:
            liste_id: List id.
            tekst: Option text.

        Returns:
            The option, or ``None``.
        """
        traef = [
            m
            for m in self.muligheder(liste_id)
            if str(m.get("vaerdiMulighed") or "").strip().casefold() == tekst.strip().casefold()
        ]
        valg = [m for m in traef if m.get("aktiv", True)] or traef
        return valg[0] if valg else None


class _FakeKatalog:
    """Stand-in for the catalogue, backed by seeded paths."""

    def __init__(self, stier: list[KatalogSti]) -> None:
        """Seed the fake.

        Args:
            stier: Valid paragraf/foranstaltning/tilbud combinations.
        """
        self._stier = stier

    def stier(self) -> list[KatalogSti]:
        """Return the seeded paths.

        Returns:
            The paths.
        """
        return list(self._stier)


class _FakeBu:
    """Stand-in for ``client.bu``."""

    def __init__(
        self,
        felter: dict[int, list[Tilbudsfelt]],
        muligheder: dict[int, list[dict[str, Any]]],
        stier: list[KatalogSti],
    ) -> None:
        """Build the BU resources.

        Args:
            felter: Active fields by tilbud id.
            muligheder: Options by list id.
            stier: Catalogue paths.
        """
        self.indsatser = _FakeIndsatser()
        self.tilbudsfelter = _FakeTilbudsfelter(felter, muligheder)
        self.katalog = _FakeKatalog(stier)

    def request(self, method: str, path: str, **_: Any) -> Any:
        """Reject raw calls, like the fake client.

        Args:
            method: HTTP method.
            path: Path.
            **_: Ignored.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError(
            f"FakeSbsysClient.bu does not support raw calls ({method} {path})."
        )


class _FakeJournalnotater:
    """Stand-in for the journal note resource, recording what it is given."""

    def __init__(self) -> None:
        """Start with no recorded notes."""
        self.oprettede: list[tuple[int, str, str]] = []
        """Notes created, as ``(sags_id, titel, notat)``. Assert against it."""
        self.kontakttidspunkter: list[datetime | None] = []
        """The contact time given for each note, in the same order."""

    def opret(
        self, sags_id: int, titel: str, notat: str, *, kontakt_tidspunkt: datetime | None = None
    ) -> Journalnotat:
        """Record a journal note.

        The case id is not checked against the seeded cases.

        Args:
            sags_id: Case id.
            titel: Note heading.
            notat: Note body.
            kontakt_tidspunkt: When the contact happened. Recorded on
                :attr:`kontakttidspunkter`.

        Returns:
            The recorded note, with a generated id.
        """
        self.oprettede.append((sags_id, titel, notat))
        self.kontakttidspunkter.append(kontakt_tidspunkt)
        return Journalnotat(Id=len(self.oprettede), SagID=sags_id, Overskrift=titel, Note=notat)


class FakeSbsysClient:
    """Drop-in replacement for :class:`~sbsys.SbsysClient` in tests.

    Use it instead of mocking this package, so every project tests against one
    shared understanding of how the client behaves::

        sbsys = FakeSbsysClient(sager={1: {"Id": 1, "SagsTitel": "Test"}})
        min_proces(sbsys)
        assert sbsys.journalnotater.oprettede

    Covers cases, parties, journalising, drafts, journal notes, user lookups,
    and on ``bu`` indsatser, tilbudsfelter and catalogue paths. Each records
    what it was given, on attributes named for it (``oprettede``,
    ``journaliserede``, ``statusser`` ...). Raw calls and anything not
    covered raise :class:`NotImplementedError` rather than silently returning
    something wrong — extend the fake, or use ``respx`` for that test.
    """

    def __init__(
        self,
        sager: dict[int, dict[str, Any]] | None = None,
        *,
        personer: dict[str, dict[str, Any]] | None = None,
        nye_cpr: dict[str, str] | None = None,
        brugere: dict[str, int] | None = None,
        egen_bruger_id: int = 1,
        sikkerhedsgrupper: dict[str, list[int]] | None = None,
        krypterede_filnavne: set[str] | None = None,
        tilbudsfelter: dict[int, list[Tilbudsfelt]] | None = None,
        vaerdilister: dict[int, list[dict[str, Any]]] | None = None,
        katalog: list[KatalogSti] | None = None,
    ) -> None:
        """Seed the fake.

        Args:
            sager: Cases keyed by id, each shaped like an SBSYS response.
            personer: Persons by CPR number, e.g.
                ``{"010101-1234": {"Id": 8, "CprNummer": "010101-1234"}}``.
            nye_cpr: Old → new CPR number, for a person who has been given a
                new one when created through SBSIP.
            brugere: User id by login, for ``opslag.bruger_for_logon``.
            sikkerhedsgrupper: Security group ids by login, for
                ``opslag.brugerinformation``.
            egen_bruger_id: The id ``opslag.egen_bruger()`` answers with.
            krypterede_filnavne: File names journalising refuses as encrypted
                e-mails.
            tilbudsfelter: Active tilbudsfelter by tilbud id.
            vaerdilister: Value-list options by list id.
            katalog: Catalogue paths.
        """
        self.sager = _FakeSager(dict(sager or {}))
        self.journalnotater = _FakeJournalnotater()
        self.parter = _FakeParter(dict(personer or {}), dict(nye_cpr or {}))
        self.dokumenter = _FakeDokumenter(set(krypterede_filnavne or ()))
        self.kladder = _FakeKladder()
        self.opslag = _FakeOpslag(dict(brugere or {}), egen_bruger_id, sikkerhedsgrupper)
        self.bu = _FakeBu(dict(tilbudsfelter or {}), dict(vaerdilister or {}), list(katalog or []))

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Reject raw endpoint calls.

        Args:
            method: HTTP method.
            path: Endpoint path.
            **kwargs: Ignored.

        Raises:
            NotImplementedError: Always. A fake cannot guess what an arbitrary
                endpoint returns, and guessing would make the test pass for
                the wrong reason.
        """
        raise NotImplementedError(
            f"FakeSbsysClient does not support raw calls ({method} {path}). "
            "Extend the fake, or use respx for this test."
        )

    def close(self) -> None:
        """Do nothing. Present so the fake matches the real client."""
        return None

    def __enter__(self) -> FakeSbsysClient:
        """Enter the context manager.

        Returns:
            This fake.
        """
        return self

    def __exit__(self, *exc: object) -> None:
        """Do nothing on leaving the context manager.

        Args:
            *exc: Exception type, value and traceback. Ignored.
        """
        return None
