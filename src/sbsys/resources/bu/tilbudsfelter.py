# src/sbsys/resources/bu/tilbudsfelter.py
"""Tilbudsfelter: the fields an indsats has beyond its period and basis."""

from __future__ import annotations

import threading
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sbsys._transport.http import Transport
from sbsys.errors import SbsysValidationError
from sbsys.models.indsats import Tilbudsfelt
from sbsys.resources._base import Resource, raekker


def _tal_tekst(tal: Decimal) -> str:
    """Write a number without trailing zeros, with a full stop.

    Args:
        tal: The number.

    Returns:
        E.g. ``"7.5"`` or ``"3"``.
    """
    tekst = format(tal.normalize(), "f")
    return tekst.rstrip("0").rstrip(".") if "." in tekst else tekst


class Tilbudsfelter(Resource):
    """Tilbudsfelt lookups and value building. Reached as ``client.bu.tilbudsfelter``.

    Every tilbud has its own set of fields: Psykolog has Visiteret,
    Sagsbehandler and Indsats; ABA has ABA gruppe, Ydelse, Timer, and so on.
    Ids differ between test and production, so fields are found **by name**,
    per tilbud.

    Only **active** fields of **active** types count. When a type is
    changed — Timer went from integer to decimal in one production
    installation — the old one is deactivated but stays in the lists.

    Everything fetched is remembered for the client's lifetime: thousands of
    indsatser share a dozen tilbud and a handful of lists.
    """

    def __init__(self, transport: Transport) -> None:
        """Bind the resource and start with empty caches.

        Args:
            transport: The Børn og Unge API's transport.
        """
        super().__init__(transport)
        self._laas = threading.Lock()
        self._typer: dict[int, dict[str, Any]] | None = None
        self._felter: dict[int, list[Tilbudsfelt]] = {}
        self._muligheder: dict[int, list[dict[str, Any]]] = {}
        self._eksterne: dict[int, str] | None = None

    def felttyper(self) -> dict[int, dict[str, Any]]:
        """Every field type, by id.

        Returns:
            The types, as the API returns them.
        """
        if self._typer is None:
            data = self._t.json("GET", "/bu_api/tilbudfelttype")
            typer = {int(t["id"]): t for t in raekker(data) if t.get("id") is not None}
            with self._laas:
                self._typer = typer
        return self._typer

    def felter(self, tilbud_id: int) -> list[Tilbudsfelt]:
        """The tilbud's active fields whose type is also active.

        Args:
            tilbud_id: The offer.

        Returns:
            The fields.
        """
        if tilbud_id not in self._felter:
            typer = self.felttyper()
            felter = []
            for f in raekker(self._t.json("GET", f"/bu_api/tilbud/{tilbud_id}/tilbudfelt")):
                if not f.get("aktiv", True) or f.get("id") is None:
                    continue
                t = typer.get(int(f.get("tilbudFeltTypeId", -1)))
                if not t or not t.get("aktiv", True):
                    continue
                liste = t.get("tilbudFeltVaerdiListeId")
                felter.append(
                    Tilbudsfelt(
                        id=int(f["id"]),
                        navn=str(t.get("navn") or ""),
                        vaerdi_type=str(t.get("vaerdiType") or ""),
                        liste_id=int(liste) if liste is not None else None,
                    )
                )
            with self._laas:
                self._felter[tilbud_id] = felter
        return self._felter[tilbud_id]

    def felt(self, tilbud_id: int, navn: str) -> Tilbudsfelt | None:
        """Find one of the tilbud's fields by name.

        Args:
            tilbud_id: The offer.
            navn: The field's name. Case and surrounding space are ignored.

        Returns:
            The field, or ``None`` when there is none — or more than one, since
            picking one of two would be a guess.
        """
        noegle = navn.strip().casefold()
        traef = [f for f in self.felter(tilbud_id) if f.navn.strip().casefold() == noegle]
        return traef[0] if len(traef) == 1 else None

    def muligheder(self, liste_id: int) -> list[dict[str, Any]]:
        """The options in a value list.

        Args:
            liste_id: The list, from :attr:`Tilbudsfelt.liste_id`.

        Returns:
            The options, as the API returns them (``id``, ``vaerdiMulighed``,
            ``aktiv``, ...).
        """
        if liste_id not in self._muligheder:
            sti = f"/bu_api/tilbudfeltvaerdiliste/{liste_id}/tilbudfeltvaerdilistemulighed"
            muligheder = raekker(self._t.json("GET", sti))
            with self._laas:
                self._muligheder[liste_id] = muligheder
        return self._muligheder[liste_id]

    def find_mulighed(self, liste_id: int, tekst: str) -> dict[str, Any] | None:
        """Find an option by its text.

        Args:
            liste_id: The list.
            tekst: The option's text. Case and surrounding space are ignored.

        Returns:
            The option — an active one if there are several with that text,
            since lists keep deactivated duplicates — or ``None``.
        """
        noegle = tekst.strip().casefold()
        traef = [
            m
            for m in self.muligheder(liste_id)
            if str(m.get("vaerdiMulighed") or "").strip().casefold() == noegle
        ]
        aktive = [m for m in traef if m.get("aktiv", True)]
        valg = aktive or traef
        return valg[0] if valg else None

    def eksterne_noegler(self) -> dict[int, str]:
        """Option id → external key, for lists fed from another system.

        A data warehouse feeding a list can put its own key on each option,
        e.g. a user's login. Matching on that is exact where matching on a
        display name is not.

        Returns:
            Option id → external key, in lower case. Options without one are
            left out.
        """
        if self._eksterne is None:
            data = self._t.json("GET", "/bu_api/externalreference/tilbudfeltvaerdilistemulighed")
            eksterne = {
                int(r["tilbudFeltVaerdiListeMulighedId"]): str(r.get("externalKey")).casefold()
                for r in raekker(data)
                if r.get("tilbudFeltVaerdiListeMulighedId") is not None and r.get("externalKey")
            }
            with self._laas:
                self._eksterne = eksterne
        return self._eksterne

    @staticmethod
    def vaerdi(
        felt: Tilbudsfelt,
        vaerdi: date | datetime | Decimal | int | float | str | None = None,
        *,
        mulighed_id: int | None = None,
    ) -> dict[str, Any]:
        """Build one value for an indsats' ``felt_vaerdier``.

        What the API wants depends on the field's type:

        * ``Datetime``: text, ``"2024-05-20T00:00:00"``.
        * ``Decimal`` and ``Int``: the number as text, with a full stop.
        * ``FreeText``: the text.
        * ``Predefined``: the chosen option's id, never text. Free text in a
          list field gives ``500``, with no way around the list.

        Args:
            felt: The field, from :meth:`felter` or :meth:`felt`.
            vaerdi: The value, for every type but ``Predefined``.
            mulighed_id: The option's id, for ``Predefined``.

        Returns:
            ``{"tilbudFeltId": ..., "vaerdi": ...}`` or
            ``{"tilbudFeltId": ..., "tilbudFeltVaerdiListeMulighedId": ...}``.

        Raises:
            SbsysValidationError: If the value does not fit the field's type.
                The message names the field, never the value.
        """
        type_ = felt.vaerdi_type.casefold()
        if type_ == "predefined":
            if mulighed_id is None:
                raise SbsysValidationError(f"'{felt.navn}' is a list field: give mulighed_id")
            return {"tilbudFeltId": felt.id, "tilbudFeltVaerdiListeMulighedId": int(mulighed_id)}
        if vaerdi is None:
            raise SbsysValidationError(f"'{felt.navn}' needs a value")
        if type_ == "datetime":
            if isinstance(vaerdi, str):
                try:
                    vaerdi = datetime.fromisoformat(vaerdi.strip())
                except ValueError as exc:
                    raise SbsysValidationError(f"'{felt.navn}' needs a date") from exc
            if not isinstance(vaerdi, date):
                raise SbsysValidationError(f"'{felt.navn}' needs a date")
            return {"tilbudFeltId": felt.id, "vaerdi": vaerdi.strftime("%Y-%m-%dT00:00:00")}
        if type_ in ("decimal", "int"):
            if isinstance(vaerdi, date | bool):
                raise SbsysValidationError(f"'{felt.navn}' needs a number")
            try:
                tal = Decimal(str(vaerdi).strip().replace(",", "."))
            except ArithmeticError as exc:
                raise SbsysValidationError(f"'{felt.navn}' needs a number") from exc
            if not tal.is_finite():
                raise SbsysValidationError(f"'{felt.navn}' needs a number")
            if type_ == "int" and tal != tal.to_integral_value():
                raise SbsysValidationError(f"'{felt.navn}' is a whole number in SBSYS")
            return {"tilbudFeltId": felt.id, "vaerdi": _tal_tekst(tal)}
        if type_ == "freetext":
            return {"tilbudFeltId": felt.id, "vaerdi": str(vaerdi)}
        raise SbsysValidationError(f"'{felt.navn}' has an unknown type '{felt.vaerdi_type}'")
