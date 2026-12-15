# src/sbsys/models/_base.py
"""Shared base class for every model parsed from SBSYS."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_pascal


class SbsysModel(BaseModel):
    """Base class for everything we parse out of SBSYS.

    Three configuration choices carry most of the weight:

    ``alias_generator=to_pascal``
        Matches SBSYS' PascalCase JSON without an explicit ``Field(alias=...)``
        on every attribute. Irregular names such as ``CPRnummer`` and
        ``SagsTitel`` are overridden where they occur.

    ``extra="allow"``
        A new field in an SBSYS release does not break parsing. Unmodelled
        values are kept and reachable through :meth:`raw`.

    ``frozen=True``
        Responses are immutable, so nothing can accidentally mutate an object
        handed to it. Build request payloads as plain dicts instead.
    """

    model_config = ConfigDict(
        alias_generator=to_pascal,
        populate_by_name=True,
        extra="allow",
        frozen=True,
    )

    def raw(self) -> dict[str, Any]:
        """Return the parsed response as a dict keyed by SBSYS-style names.

        This is a dump of the model, not the bytes SBSYS sent: every modelled
        field is present (``None`` when SBSYS left it out), under this
        package's alias, and unmodelled fields keep SBSYS' own names. To see
        exactly what an endpoint answered, use ``client.request(...)``.

        Returns:
            A dict of the modelled and unmodelled fields.
        """
        return self.model_dump(by_alias=True)
