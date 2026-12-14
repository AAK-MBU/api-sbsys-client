# src/sbsys/models/indsats.py
"""The Børn og Unge API's objects: indsatser and tilbudsfelter.

That API is camelCase, unlike the PascalCase web API, so these models have
their own base class.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

ENHEDSTYPER = ("Time", "Doegn", "Uge", "Maaned", "Aar", "Stk")
"""The units an indsats' ``antalEnheder`` can be counted in."""


class BuModel(BaseModel):
    """Base class for objects from the Børn og Unge API.

    Same choices as :class:`~sbsys.models._base.SbsysModel` — unknown fields
    kept, immutable — but with camelCase aliases.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="allow",
        frozen=True,
    )

    def raw(self) -> dict[str, Any]:
        """Return the object as the API sent it.

        Returns:
            A dict keyed by the API's own field names, including fields this
            package does not model.
        """
        return self.model_dump(by_alias=True)


class Indsats(BuModel):
    """An indsats (``sag_foranstaltning``): a measure granted on a case.

    Attributes:
        id: The indsats' id. The API calls it ``foranstaltningSagId`` when
            creating and ``id`` when listing.
        sag_id: The case it is on.
        paragraf_id: Legal basis.
        foranstaltning_id: The measure.
        tilbud_id: The offer — which also decides the indsats' tilbudsfelter.
        start: First day of the period.
        slut: Last day of the period, if it has ended.
    """

    id: int = Field(validation_alias=AliasChoices("foranstaltningSagId", "id"))
    sag_id: int | None = None
    paragraf_id: int | None = None
    foranstaltning_id: int | None = None
    tilbud_id: int | None = None
    start: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices("startDato", "periodeStart"),
        serialization_alias="startDato",
    )
    slut: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices("slutDato", "periodeSlut"),
        serialization_alias="slutDato",
    )


@dataclass(frozen=True)
class Tilbudsfelt:
    """An active field on one tilbud, with its type's properties.

    Attributes:
        id: The field's *own* id — what a value is sent against as
            ``tilbudFeltId``. Not the type's id.
        navn: The type's name, which is what the caseworker sees. Fields are
            found by name because ids differ between test and production.
        vaerdi_type: ``Datetime``, ``FreeText``, ``Decimal``, ``Int`` or
            ``Predefined`` (a choice from a list).
        liste_id: For ``Predefined``: the value list to choose from.
    """

    id: int
    navn: str
    vaerdi_type: str
    liste_id: int | None = None


@dataclass(frozen=True)
class KatalogSti:
    """One valid combination of paragraf, foranstaltning and tilbud.

    An indsats needs all three ids, and they must belong together. Taking
    them from one path in the catalogue guarantees that.

    Attributes:
        paragraf_id: Legal basis.
        paragraf_navn: Its name.
        foranstaltning_id: The measure.
        foranstaltning_navn: Its name.
        tilbud_id: The offer.
        tilbud_navn: Its name.
    """

    paragraf_id: int
    paragraf_navn: str
    foranstaltning_id: int
    foranstaltning_navn: str
    tilbud_id: int
    tilbud_navn: str
