# src/sbsys/resources/sager.py
"""Cases: lookup, search, creation and updates."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from sbsys._transport.pagination import DEFAULT_PAGE_SIZE, paginate
from sbsys.errors import SbsysValidationError
from sbsys.models.part import PartType
from sbsys.models.sag import Delforloeb, Sag
from sbsys.resources._base import Resource, normaliser_cpr


class Sager(Resource):
    """Operations on cases. Reached as ``client.sager``."""

    def hent(self, sags_id: int) -> Sag:
        """Fetch a single case.

        Args:
            sags_id: Internal case id.

        Returns:
            The case.

        Raises:
            SbsysNotFoundError: If no case has that id.
        """
        return Sag.model_validate(self._t.json("GET", f"/api/sag/{sags_id}"))

    def soeg(
        self,
        kriterier: dict[str, Any] | None = None,
        *,
        max_antal: int | None = None,
        side_stoerrelse: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[Sag]:
        """Search for cases.

        Criteria are passed to ``/api/sag/search`` unchanged, so every SBSYS
        search field is available without this package having to wrap them one
        by one. Results are fetched lazily, one page at a time — a search
        matching thousands of cases costs one request until you consume past
        the first page.

        Args:
            kriterier: Search body as SBSYS expects it, e.g.
                ``{"SagsTitel": "Underretning"}``. Paging fields are added
                automatically and must not be included.
            max_antal: Stop after this many cases. ``None`` means no limit.
            side_stoerrelse: Cases fetched per request.

        Yields:
            Matching cases, in the order SBSYS returned them.
        """
        body = dict(kriterier or {})

        def fetch(side: int, stoerrelse: int) -> dict[str, Any]:
            """Fetch one page of search results.

            Args:
                side: One-based page number.
                stoerrelse: Rows to request.

            Returns:
                The decoded response body, or an empty result set if SBSYS
                answered with something other than a JSON object.
            """
            payload = {**body, "PageNumber": side, "PageSize": stoerrelse}
            result = self._t.json("POST", "/api/sag/search", json=payload, retry=True)
            return result if isinstance(result, dict) else {"Results": []}

        return paginate(fetch, Sag.model_validate, page_size=side_stoerrelse, max_items=max_antal)

    def soeg_paa_cpr(
        self, cpr: str, *, skabelon_ider: list[int] | None = None, **kwargs: Any
    ) -> Iterator[Sag]:
        """Search for cases where a citizen is the primary party.

        Cases where the citizen is only a secondary party are not returned.
        Use :meth:`soeg` with your own criteria for that.

        Args:
            cpr: CPR number, with or without a hyphen.
            skabelon_ider: Only cases created from these templates. SBSYS
                filters on them itself (``SagsSkabeloner``), which is far
                cheaper than fetching every case the citizen has.
            **kwargs: Passed through to :meth:`soeg`.

        Yields:
            Matching cases.

        Raises:
            SbsysValidationError: If the CPR number is malformed. Raised on
                first iteration, not at call time, because this is a generator.
        """
        kriterier: dict[str, Any] = {"PrimaerPerson": {"CprNummer": normaliser_cpr(cpr)}}
        if skabelon_ider:
            kriterier["SagsSkabeloner"] = list(skabelon_ider)
        return self.soeg(kriterier, **kwargs)

    def opret_fra_skabelon(
        self,
        *,
        titel: str,
        skabelon_id: int,
        sagsbehandler_id: int,
        part_id: int | None = None,
        part_type: PartType = PartType.PERSON,
        ansaettelsessted_id: int | None = None,
        emneplan_nummer: str | None = None,
        facet: str | None = None,
        ekstra_parter: list[tuple[int, PartType]] | None = None,
    ) -> Sag:
        """Create a case from a case template.

        The party is set as both the primary party and the first party.
        Further parties go in ``ekstra_parter`` or are added afterwards with
        :meth:`tilfoej_part`.

        Status, dates, a description and the case type cannot be given here:
        the creation model (``CreateSagFromSkabelonDto``) has no fields for
        them. The case type comes from the template; set the status
        afterwards with :meth:`saet_status`.

        A protected template (``ErBeskyttet``) *requires* a caseworker, or
        SBSYS answers ``400`` "Sagen skal beskyttes, men skabelonen angiver
        ikke en behandler".

        This request is never retried. A replayed creation produces duplicate
        cases, and a timeout does not tell you whether the case was created —
        search before creating again.

        Args:
            titel: Case title. Must not be blank.
            skabelon_id: Template id, from ``client.opslag.sagsskabeloner()``.
            sagsbehandler_id: Caseworker id, from
                ``client.opslag.bruger_for_logon()``.
            part_id: SBSYS party id — not a CPR or CVR number. Look it up with
                ``client.parter.find_person()``. Leave out only for templates
                that allow a case without a party, such as subject cases.
            part_type: Whether the party is a person or a company.
            ansaettelsessted_id: Id of the employment unit (ansættelsessted)
                that owns the case, from ``client.opslag.afdelinger()``. Left
                out, SBSYS uses the template's or the caseworker's.
            emneplan_nummer: KLE number, e.g. ``"17.01.05"``.
            facet: KLE facet, e.g. ``"G01"``.
            ekstra_parter: More parties, as ``(party id, type)``.

        Returns:
            The created case. :attr:`Sag.nummer` is the case number as text.

        Raises:
            SbsysValidationError: If the title is blank.
            SbsysAPIError: If SBSYS rejects the creation.
        """
        if not titel.strip():
            raise SbsysValidationError("Case title must not be blank")
        body: dict[str, Any] = {
            "SagsTitel": titel,
            "SkabelonId": skabelon_id,
            "SagsBehandlerID": sagsbehandler_id,
        }
        parter = []
        if part_id is not None:
            primaer = {"PartId": part_id, "PartType": str(part_type)}
            body["PrimaryPart"] = primaer
            parter.append(primaer)
        parter += [{"PartId": pid, "PartType": str(ptype)} for pid, ptype in ekstra_parter or []]
        if parter:
            body["Parts"] = parter
        if ansaettelsessted_id is not None:
            # A reference object here (BaseUuidDto), not the external
            # reference model another endpoint uses.
            body["Ansaettelsessted"] = {"Id": ansaettelsessted_id}
        if emneplan_nummer is not None:
            body["EmneplanNummer"] = emneplan_nummer
        if facet is not None:
            body["Facet"] = facet
        return Sag.model_validate(self._t.json("POST", "/api/sag/template", json=body, retry=False))

    def opdater(self, sags_id: int, aendringer: dict[str, Any]) -> Sag:
        """Update fields on a case.

        SBSYS only offers a full ``PUT`` of the case, so the case is fetched,
        the changes are laid over it (top-level keys only), and the whole
        object is sent back. Nested values such as ``Sagsstatus`` replace the
        existing object entirely, so pass them whole.

        Not retried. Another change made between the fetch and the ``PUT`` is
        overwritten.

        Args:
            sags_id: Internal case id.
            aendringer: Fields to change, keyed by SBSYS' own field names.

        Returns:
            The updated case as SBSYS returns it.

        Raises:
            SbsysValidationError: If no changes were given.
            SbsysConflictError: If the case cannot be changed, e.g. because it
                is closed.
        """
        if not aendringer:
            raise SbsysValidationError("No changes given")
        sag = dict(self._t.json("GET", f"/api/sag/{sags_id}"))
        sag.update(aendringer)
        return Sag.model_validate(self._t.json("PUT", f"/api/sag/{sags_id}", json=sag, retry=False))

    def tilfoej_part(self, sags_id: int, part_id: int, part_type: PartType) -> None:
        """Attach another party to a case.

        Args:
            sags_id: Internal case id.
            part_id: SBSYS party id.
            part_type: Whether the party is a person or a company.

        Raises:
            SbsysAPIError: If SBSYS rejects the request, including when the
                party is already attached.
        """
        self._t.request(
            "POST",
            f"/api/sag/{sags_id}/part",
            json={"PartId": part_id, "PartType": str(part_type)},
            retry=False,
        )

    def saet_status(self, sags_id: int, status_id: int, kommentar: str | None = None) -> None:
        """Set a case's status.

        A case cannot be given a status when it is created; this is the only
        way. Set the comment and anything else first: a closed status can lock
        the case against further changes.

        Args:
            sags_id: Internal case id.
            status_id: Status id, from ``client.opslag.statusser()``.
            kommentar: Reason for the change, shown in the case history.

        Raises:
            SbsysAPIError: If SBSYS rejects the status.
        """
        body: dict[str, Any] = {"SagsStatusID": status_id}
        if kommentar is not None:
            body["Kommentar"] = kommentar
        self._t.request("PUT", f"/api/sag/{sags_id}/status", json=body)

    def saet_kommentar(self, sags_id: int, kommentar: str) -> bool:
        """Set the case's free-text comment, unless it already says that.

        There is no endpoint for the comment alone, so this fetches the whole
        case and sends it back, like :meth:`opdater`. Comparing first makes
        the call safe to repeat: a rerun after a lost response sends nothing.

        Args:
            sags_id: Internal case id.
            kommentar: The comment.

        Returns:
            ``True`` if the comment was changed, ``False`` if it already said
            that (ignoring differences in whitespace and line endings).

        Raises:
            SbsysConflictError: If the case cannot be changed, e.g. because it
                is closed.
        """
        sag = dict(self._t.json("GET", f"/api/sag/{sags_id}"))
        if _samme_tekst(sag.get("Kommentar"), kommentar):
            return False
        sag["Kommentar"] = kommentar
        self._t.request("PUT", f"/api/sag/{sags_id}", json=sag, retry=False)
        return True

    def hent_adgangsliste(self, sags_id: int) -> dict[str, Any]:
        """Fetch the case's access list (security set).

        Returned as SBSYS sent it, because :meth:`opdater_adgangsliste`
        replaces the whole list and must get every field back unchanged.
        ``Brugere`` is what the SBSYS client shows as *Personer*,
        ``Sikkerhedsgrupper`` as *Grupper*.

        Args:
            sags_id: Internal case id.

        Returns:
            The security set.
        """
        return dict(self._t.json("GET", f"/api/sag/{sags_id}/securityset"))

    def opdater_adgangsliste(self, sags_id: int, adgangsliste: dict[str, Any]) -> None:
        """Replace the case's access list.

        The ``PUT`` *replaces* the list: anyone or any group left out loses
        access. Always start from :meth:`hent_adgangsliste`, or use
        :meth:`tilfoej_til_adgangsliste`. The set keeps its id; only its
        contents change.

        Args:
            sags_id: Internal case id.
            adgangsliste: The complete security set.
        """
        self._t.request("PUT", f"/api/sag/{sags_id}/securityset", json=adgangsliste)

    def tilfoej_til_adgangsliste(self, sags_id: int, bruger_ider: list[int]) -> list[int]:
        """Give users access to a case by adding them to its access list.

        Fetches the list, adds the users not already on it under ``Brugere``
        (*Personer*), and sends the whole list back. Groups and existing users
        are kept. Nothing is sent when everyone is already there, so the call
        is safe to repeat.

        Verified in production 11-12-2026: ``{"Id": n}`` per user is enough.

        Args:
            sags_id: Internal case id.
            bruger_ider: SBSYS user ids.

        Returns:
            The ids that were added, in the order given.
        """
        liste = self.hent_adgangsliste(sags_id)
        brugere = list(liste.get("Brugere") or [])
        findes = {int(b["Id"]) for b in brugere if isinstance(b, dict) and b.get("Id") is not None}
        nye: list[int] = []
        for bruger_id in bruger_ider:
            if int(bruger_id) not in findes and int(bruger_id) not in nye:
                nye.append(int(bruger_id))
        if nye:
            liste["Brugere"] = brugere + [{"Id": i} for i in nye]
            self.opdater_adgangsliste(sags_id, liste)
        return nye

    def hent_delforloeb(self, sags_id: int) -> list[Delforloeb]:
        """List the case's delforløb, the named sections documents go in.

        Args:
            sags_id: Internal case id.

        Returns:
            The delforløb, or an empty list.
        """
        data = self._t.json("GET", f"/api/sag/{sags_id}/delforloeb")
        return [Delforloeb.model_validate(r) for r in data or [] if isinstance(r, dict)]


def _samme_tekst(a: Any, b: str) -> bool:
    """Compare two texts the way a reader would.

    SBSYS may store a comment with other line endings or trailing spaces
    than were sent.

    Args:
        a: Text from SBSYS, possibly ``None``.
        b: Text we want.

    Returns:
        Whether they are the same apart from whitespace.
    """
    return " ".join(str(a or "").split()) == " ".join(b.split())
