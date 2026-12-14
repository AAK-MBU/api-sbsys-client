# src/sbsys/hosts.py
"""Other SBSYS hosts that accept the same token as the web API."""

from __future__ import annotations

from functools import cached_property
from typing import Any

import httpx

from sbsys._transport.http import Transport
from sbsys.resources.bu.indsatser import Indsatser
from sbsys.resources.bu.katalog import Katalog
from sbsys.resources.bu.tilbudsfelter import Tilbudsfelter


class SbsysHost:
    """Raw access to one host: the Børn og Unge API or the SBSIP gateway.

    Reached as ``client.bu`` and ``client.sbsip``. Shares the client's token,
    so no extra login happens, and has its own connection pool, rate limit
    and failure count — a slow host does not throttle the others.

    Raw requests only; the Børn og Unge API has typed resources on
    :class:`BoernOgUnge`.
    """

    def __init__(self, transport: Transport) -> None:
        """Bind to a transport owned by the client.

        Args:
            transport: The host's transport. Closed by the client, not here.
        """
        self._t = transport

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call an endpoint on this host and get the decoded body back.

        Args:
            method: HTTP method.
            path: Path relative to the host, e.g.
                ``"/bu_api/sag/123/sag_foranstaltninger"``.
            **kwargs: ``json``, ``params``, ``files``, ``data``, ``headers``,
                ``retry`` and ``accept``, as taken by the transport.

        Returns:
            The decoded JSON body, ``None`` for an empty response, or raw text
            for a non-JSON content type.

        Raises:
            SbsysAPIError: If the host returns an unsuccessful status.
        """
        return self._t.json(method, path, **kwargs)

    def response(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Like :meth:`request`, but return the response itself.

        For when the status matters as much as the body, e.g. telling a
        ``404`` listed in ``accept`` apart from a ``200``.

        Args:
            method: HTTP method.
            path: Path relative to the host.
            **kwargs: As for :meth:`request`.

        Returns:
            The response.

        Raises:
            SbsysAPIError: If the host returns an unsuccessful status that is
                not listed in ``accept``.
        """
        return self._t.request(method, path, **kwargs)


class BoernOgUnge(SbsysHost):
    """The Børn og Unge API, reached as ``client.bu``.

    A separate service on its own host (``SBSYS_BU_BASE_URL``) holding
    indsatser, the catalogue of paragraffer, foranstaltninger and tilbud, and
    tilbudsfelter. Raw :meth:`request` and :meth:`response` still work for
    anything not wrapped.
    """

    @cached_property
    def indsatser(self) -> Indsatser:
        """Indsatser on cases."""
        return Indsatser(self._t)

    @cached_property
    def katalog(self) -> Katalog:
        """Paragraffer, foranstaltninger, tilbud and udslagsgivende forhold."""
        return Katalog(self._t)

    @cached_property
    def tilbudsfelter(self) -> Tilbudsfelter:
        """Tilbudsfelter, their value lists, and building values for them."""
        return Tilbudsfelter(self._t)
