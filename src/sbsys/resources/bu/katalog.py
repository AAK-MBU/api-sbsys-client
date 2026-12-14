# src/sbsys/resources/bu/katalog.py
"""The catalogue: paragraffer, foranstaltninger, tilbud and their reasons."""

from __future__ import annotations

from typing import Any

from sbsys.models.indsats import KatalogSti
from sbsys.resources._base import Resource, raekker


class Katalog(Resource):
    """Catalogue lookups. Reached as ``client.bu.katalog``.

    Ids differ between test and production, so look them up — by name, or
    from a mapping your own project maintains — rather than hard-coding them.
    """

    def foranstaltningskatalog(self) -> list[dict[str, Any]]:
        """The whole catalogue as a tree.

        Paragraffer, each with ``foranstaltninger``, each with ``tilbuds``
        (sic). Use :meth:`stier` for a flat list.

        Returns:
            The tree, as the API returns it.
        """
        return raekker(self._t.json("GET", "/bu_api/foranstaltning/katalog"))

    def stier(self) -> list[KatalogSti]:
        """Every valid paragraf → foranstaltning → tilbud combination.

        Returns:
            One entry per tilbud per place it occurs in the catalogue. The
            same tilbud can sit under several paragraffer; pick the path, not
            the tilbud alone.
        """
        stier = []
        for p in self.foranstaltningskatalog():
            for f in p.get("foranstaltninger") or []:
                if not isinstance(f, dict):
                    continue
                for t in f.get("tilbuds") or []:
                    if not isinstance(t, dict) or t.get("id") is None:
                        continue
                    stier.append(
                        KatalogSti(
                            paragraf_id=int(p["id"]),
                            paragraf_navn=str(p.get("navn") or ""),
                            foranstaltning_id=int(f["id"]),
                            foranstaltning_navn=str(f.get("navn") or ""),
                            tilbud_id=int(t["id"]),
                            tilbud_navn=str(t.get("navn") or ""),
                        )
                    )
        return stier

    def paragraffer(self) -> list[dict[str, Any]]:
        """Every paragraf.

        Returns:
            The paragraffer, as the API returns them.
        """
        return raekker(self._t.json("GET", "/bu_api/paragraf"))

    def tilbud(self) -> list[dict[str, Any]]:
        """Every tilbud.

        Returns:
            The tilbud, as the API returns them.
        """
        return raekker(self._t.json("GET", "/bu_api/tilbud"))

    def udslagsgivende_forhold(self) -> list[dict[str, Any]]:
        """Every udslagsgivende forhold (the reason an indsats was granted).

        Returns:
            The reasons, as the API returns them.
        """
        return raekker(self._t.json("GET", "/bu_api/udslagsgivende_forhold"))

    def health(self) -> Any:
        """The service's health check — cheap proof that host and token work.

        Note the path: ``/api/health``, not ``/bu_api/health``.

        Returns:
            The answer, as the service sends it.
        """
        return self._t.json("GET", "/api/health")
