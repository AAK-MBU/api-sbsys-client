# src/sbsys/resources/bu/indsatser.py
"""Indsatser (``sag_foranstaltning``) on the Børn og Unge API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sbsys.errors import SbsysAPIError, SbsysValidationError
from sbsys.models.indsats import ENHEDSTYPER, Indsats
from sbsys.resources._base import Resource, raekker


def _dag(vaerdi: date | datetime | str | None) -> str | None:
    """Format a period date the way the API takes it.

    Args:
        vaerdi: A date, a datetime, an ISO string, or ``None``.

    Returns:
        ``YYYY-MM-DD``, or ``None``.
    """
    if vaerdi is None:
        return None
    if isinstance(vaerdi, str):
        return vaerdi[:10]
    return vaerdi.strftime("%Y-%m-%d")


class Indsatser(Resource):
    """Indsats operations. Reached as ``client.bu.indsatser``."""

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
        udslagsgivende_forhold_ider: list[int] | None = None,
        felt_vaerdier: list[dict[str, Any]] | None = None,
        ekstra: dict[str, Any] | None = None,
    ) -> Indsats:
        """Create an indsats on a case.

        The three ids must belong together; take them from one
        :class:`~sbsys.models.indsats.KatalogSti`.

        **Tilbudsfelter go in here**, as ``felt_vaerdier``. A mandatory field
        cannot be filled in afterwards — the creation itself is rejected.
        Build them with ``client.bu.tilbudsfelter.vaerdi()``.

        Economy fields (``antalVederlag``, ``tillaegsPrisPerEnhed``,
        ``engangsTillaeg``, ``antalDoegn``) are not arguments; pass them in
        ``ekstra`` if you need them. If the tilbud has rates, SBSYS computes
        prices on its own regardless.

        Never retried: a replay would create the indsats twice. After a
        timeout, check with :meth:`find_ens` before trying again.

        Args:
            sags_id: Internal case id.
            paragraf_id: Legal basis.
            foranstaltning_id: The measure.
            tilbud_id: The offer.
            periode_start: First day. Required: an indsats without a period
                is not an indsats.
            periode_slut: Last day, if it has ended.
            antal_enheder: Extent, e.g. hours per week.
            enhedstype: Unit of ``antal_enheder``: one of
                :data:`~sbsys.models.indsats.ENHEDSTYPER`.
            udslagsgivende_forhold_ider: Ids from
                ``client.bu.katalog.udslagsgivende_forhold()``. Required in
                SBSYS' user interface, though not by the API.
            felt_vaerdier: Tilbudsfelt values.
            ekstra: More fields, by the API's own names. Given values win.

        Returns:
            The created indsats.

        Raises:
            SbsysValidationError: If ``antal_enheder`` has no valid unit.
            SbsysAPIError: If the API rejects the indsats. A free-text value
                in a list field gives ``500``, not ``400``.
        """
        if antal_enheder is not None and enhedstype not in ENHEDSTYPER:
            raise SbsysValidationError(
                f"antal_enheder needs an enhedstype, one of {', '.join(ENHEDSTYPER)}"
            )
        body: dict[str, Any] = {
            "sagId": sags_id,
            "paragrafId": paragraf_id,
            "foranstaltningId": foranstaltning_id,
            "tilbudId": tilbud_id,
            "periodeStart": _dag(periode_start),
        }
        if periode_slut is not None:
            body["periodeSlut"] = _dag(periode_slut)
        if antal_enheder is not None:
            body["antalEnheder"] = antal_enheder
            body["antalEnhederEnhedsType"] = enhedstype
        if udslagsgivende_forhold_ider:
            body["udslagsgivendeForholdIds"] = list(udslagsgivende_forhold_ider)
        if felt_vaerdier:
            body["feltVaerdier"] = list(felt_vaerdier)
        body.update(ekstra or {})
        data = self._t.json("POST", "/bu_api/sag_foranstaltning", json=body, retry=False)
        if not isinstance(data, dict) or not (data.get("foranstaltningSagId") or data.get("id")):
            raise SbsysAPIError(
                200, "POST", "/bu_api/sag_foranstaltning", "No indsats id in the answer"
            )
        return Indsats.model_validate(data)

    def hent_paa_sag(self, sags_id: int) -> list[Indsats]:
        """List the indsatser on a case.

        Note that ``GET /bu_api/sag_foranstaltning/{id}`` looks like "fetch
        one indsats" but is not: per the service's own description it lists
        every indsats on every case *with that primary party*. Its ``{id}`` is
        a party. Use :meth:`hent_for_part` if that is what you want.

        Args:
            sags_id: Internal case id.

        Returns:
            The indsatser, or an empty list (also when the API answers
            ``204`` or ``404`` for a case without any).
        """
        data = self._t.json("GET", f"/bu_api/sag/{sags_id}/sag_foranstaltninger", accept=(204, 404))
        return [Indsats.model_validate(r) for r in raekker(data) if r.get("id") is not None]

    def hent_for_part(self, part_id: int) -> list[dict[str, Any]]:
        """List every indsats on every case with this primary party.

        Args:
            part_id: SBSYS party id.

        Returns:
            The indsatser, as the API returns them.
        """
        return raekker(
            self._t.json("GET", f"/bu_api/sag_foranstaltning/{part_id}", accept=(204, 404))
        )

    def find_ens(
        self,
        sags_id: int,
        *,
        tilbud_id: int,
        paragraf_id: int,
        periode_start: date | datetime | str,
        periode_slut: date | datetime | str | None = None,
    ) -> list[Indsats]:
        """Find indsatser on the case that match on a natural key.

        For detecting an indsats a previous run created but never got the
        answer for. Same tilbud, paragraf and start date is a match; the end
        date is compared only when the API reports one, because an unknown
        field name would otherwise make every indsats look new — and give a
        duplicate on every rerun.

        This is not enough on its own: two different indsatser of the same
        kind on one case can share a period. Remove the ones you already know
        about before concluding that a match is the lost one.

        Args:
            sags_id: Internal case id.
            tilbud_id: The offer.
            paragraf_id: Legal basis.
            periode_start: First day.
            periode_slut: Last day, if any.

        Returns:
            Matching indsatser.
        """
        start = _dag(periode_start)
        slut = _dag(periode_slut) or ""
        fundne = []
        for indsats in self.hent_paa_sag(sags_id):
            if indsats.tilbud_id != tilbud_id or indsats.paragraf_id != paragraf_id:
                continue
            if _dag(indsats.start) != start:
                continue
            # model_fields_set: the API sent the field, even if it was null.
            if "slut" in indsats.model_fields_set and (_dag(indsats.slut) or "") != slut:
                continue
            fundne.append(indsats)
        return fundne

    def opdater(self, indsats_id: int, indsats: dict[str, Any]) -> dict[str, Any]:
        """Replace an indsats.

        Args:
            indsats_id: The indsats' id.
            indsats: The whole indsats, by the API's own field names.

        Returns:
            The API's answer.
        """
        return dict(
            self._t.json(
                "PUT", f"/bu_api/sag_foranstaltning/{indsats_id}", json=indsats, retry=False
            )
            or {}
        )

    def soeg(self, kriterier: dict[str, Any]) -> list[dict[str, Any]]:
        """Search for indsatser.

        Criteria are passed unchanged. To find the indsatser on one case,
        :meth:`hent_paa_sag` needs no guessing at criteria names.

        Args:
            kriterier: Search body, by the API's own field names.

        Returns:
            Matching indsatser, as the API returns them.
        """
        return raekker(
            self._t.json("POST", "/bu_api/sag_foranstaltning/search", json=kriterier, retry=True)
        )

    def tilfoej_feltvaerdi(self, indsats_id: int, felt_vaerdi: dict[str, Any]) -> Any:
        """Add one tilbudsfelt value to an existing indsats.

        Only for optional fields. A mandatory field must be in
        :meth:`opret`'s ``felt_vaerdier``, or the creation is rejected.

        Args:
            indsats_id: The indsats' id.
            felt_vaerdi: One value, as built by
                ``client.bu.tilbudsfelter.vaerdi()``.

        Returns:
            The API's answer.
        """
        return self._t.json(
            "POST",
            f"/bu_api/sag_foranstaltning/{indsats_id}/tilbudfeltvaerdi",
            json=felt_vaerdi,
            retry=False,
        )
