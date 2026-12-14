"""The Børn og Unge API: indsatser, catalogue and tilbudsfelter."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx

from sbsys import (
    BoernOgUnge,
    SbsysAPIError,
    SbsysClient,
    SbsysSettings,
    SbsysValidationError,
    Tilbudsfelt,
)
from tests.conftest import BASE_URL, TOKEN_URL

BU = "https://bu.test.local"


def _body(route: respx.Route) -> Any:
    """The JSON body of the route's last request.

    Returns:
        The decoded body.
    """
    return json.loads(route.calls.last.request.content)


@pytest.fixture
def bu(token_route) -> Iterator[BoernOgUnge]:
    """The Børn og Unge API of a client with it configured.

    Yields:
        ``client.bu``.
    """
    settings = SbsysSettings(
        base_url=BASE_URL,
        token_url=TOKEN_URL,
        client_id="c",
        client_secret="s",
        username="u",
        password="p",
        bu_base_url=f"{BU}/bu_api",
        _env_file=None,
    )
    with SbsysClient(settings) as c:
        yield c.bu


def test_bu_er_stadig_en_raa_vaert(respx_mock, bu):
    """client.bu keeps its raw request from 0.2.0."""
    respx_mock.get(f"{BU}/bu_api/x").mock(return_value=httpx.Response(200, json=[1]))

    assert bu.request("GET", "/bu_api/x") == [1]


# --- indsatser ------------------------------------------------------------


def test_opret_indsats(respx_mock, bu):
    """Period, extent, reasons and field values all go in the one request."""
    route = respx_mock.post(f"{BU}/bu_api/sag_foranstaltning").mock(
        return_value=httpx.Response(200, json={"foranstaltningSagId": 67})
    )

    indsats = bu.indsatser.opret(
        183,
        paragraf_id=1,
        foranstaltning_id=2,
        tilbud_id=3,
        periode_start=date(2024, 5, 20),
        periode_slut="2024-12-31T00:00:00",
        antal_enheder=5,
        enhedstype="Time",
        udslagsgivende_forhold_ider=[23],
        felt_vaerdier=[{"tilbudFeltId": 9, "vaerdi": "x"}],
    )

    assert indsats.id == 67
    assert _body(route) == {
        "sagId": 183,
        "paragrafId": 1,
        "foranstaltningId": 2,
        "tilbudId": 3,
        "periodeStart": "2024-05-20",
        "periodeSlut": "2024-12-31",
        "antalEnheder": 5,
        "antalEnhederEnhedsType": "Time",
        "udslagsgivendeForholdIds": [23],
        "feltVaerdier": [{"tilbudFeltId": 9, "vaerdi": "x"}],
    }


def test_opret_indsats_gentages_ikke(respx_mock, bu):
    """A replayed creation would give the case the indsats twice."""
    route = respx_mock.post(f"{BU}/bu_api/sag_foranstaltning").mock(
        return_value=httpx.Response(503)
    )

    with pytest.raises(SbsysAPIError):
        bu.indsatser.opret(
            1, paragraf_id=1, foranstaltning_id=2, tilbud_id=3, periode_start=date(2024, 1, 1)
        )

    assert route.call_count == 1


def test_antal_uden_enhedstype_afvises(bu):
    """SBSYS only takes the listed units."""
    with pytest.raises(SbsysValidationError, match="Doegn"):
        bu.indsatser.opret(
            1,
            paragraf_id=1,
            foranstaltning_id=2,
            tilbud_id=3,
            periode_start=date(2024, 1, 1),
            antal_enheder=3,
            enhedstype="Timer",
        )


def test_opret_uden_id_i_svaret_er_en_fejl(respx_mock, bu):
    """An answer without an id cannot be stored, so it is not a success."""
    respx_mock.post(f"{BU}/bu_api/sag_foranstaltning").mock(
        return_value=httpx.Response(200, json={})
    )

    with pytest.raises(SbsysAPIError, match="No indsats id"):
        bu.indsatser.opret(
            1, paragraf_id=1, foranstaltning_id=2, tilbud_id=3, periode_start="2024-01-01"
        )


@pytest.mark.parametrize("svar", [httpx.Response(204), httpx.Response(404)])
def test_sag_uden_indsatser(respx_mock, bu, svar):
    """No indsatser is an empty list, however the API says it."""
    respx_mock.get(f"{BU}/bu_api/sag/5/sag_foranstaltninger").mock(return_value=svar)

    assert bu.indsatser.hent_paa_sag(5) == []


def test_find_ens_paa_naturlig_noegle(respx_mock, bu):
    """Same tilbud, paragraf and start; the end date only when reported."""
    respx_mock.get(f"{BU}/bu_api/sag/5/sag_foranstaltninger").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "tilbudId": 3, "paragrafId": 1, "startDato": "2024-05-20T00:00:00"},
                {"id": 2, "tilbudId": 3, "paragrafId": 1, "startDato": "2024-05-21T00:00:00"},
                {"id": 3, "tilbudId": 4, "paragrafId": 1, "startDato": "2024-05-20T00:00:00"},
                {
                    "id": 4,
                    "tilbudId": 3,
                    "paragrafId": 1,
                    "startDato": "2024-05-20T00:00:00",
                    "slutDato": "2024-06-30T00:00:00",
                },
            ],
        )
    )

    fundne = bu.indsatser.find_ens(5, tilbud_id=3, paragraf_id=1, periode_start=date(2024, 5, 20))

    assert [i.id for i in fundne] == [1]


def test_hent_for_part_bruger_part_id(respx_mock, bu):
    """The per-party endpoint is the one that looks like 'fetch one indsats'."""
    route = respx_mock.get(f"{BU}/bu_api/sag_foranstaltning/77").mock(
        return_value=httpx.Response(200, json=[{"id": 1}])
    )

    assert bu.indsatser.hent_for_part(77) == [{"id": 1}]
    assert route.called


def test_tilfoej_feltvaerdi(respx_mock, bu):
    """An optional field can be added afterwards."""
    route = respx_mock.post(f"{BU}/bu_api/sag_foranstaltning/67/tilbudfeltvaerdi").mock(
        return_value=httpx.Response(200, json={})
    )

    bu.indsatser.tilfoej_feltvaerdi(67, {"tilbudFeltId": 9, "vaerdi": "x"})

    assert _body(route) == {"tilbudFeltId": 9, "vaerdi": "x"}


# --- katalog --------------------------------------------------------------


def test_katalog_stier(respx_mock, bu):
    """The tree flattens to one path per tilbud per place."""
    respx_mock.get(f"{BU}/bu_api/foranstaltning/katalog").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": 1,
                    "navn": "§ 11",
                    "foranstaltninger": [
                        {
                            "id": 2,
                            "navn": "Rådgivning",
                            "tilbuds": [{"id": 3, "navn": "Psykolog"}, {"id": 4, "navn": "ABA"}],
                        }
                    ],
                }
            ],
        )
    )

    stier = bu.katalog.stier()

    assert [(s.paragraf_id, s.foranstaltning_id, s.tilbud_id, s.tilbud_navn) for s in stier] == [
        (1, 2, 3, "Psykolog"),
        (1, 2, 4, "ABA"),
    ]


def test_health_ligger_under_api(respx_mock, bu):
    """The health check is /api/health, not /bu_api/health."""
    route = respx_mock.get(f"{BU}/api/health").mock(return_value=httpx.Response(200, json={}))

    bu.katalog.health()

    assert route.called


# --- tilbudsfelter --------------------------------------------------------


@pytest.fixture
def felter_mock(respx_mock):
    """A tilbud with an active field, an inactive one, and one of an inactive type.

    Returns:
        The route for the tilbud's fields, to count calls.
    """
    respx_mock.get(f"{BU}/bu_api/tilbudfelttype").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 10, "navn": "Timer", "vaerdiType": "Decimal", "aktiv": True},
                {"id": 11, "navn": "Timer", "vaerdiType": "Int", "aktiv": False},
                {
                    "id": 12,
                    "navn": "Sagsbehandler",
                    "vaerdiType": "Predefined",
                    "tilbudFeltVaerdiListeId": 5,
                },
                {"id": 13, "navn": "Visiteret", "vaerdiType": "Datetime", "aktiv": True},
            ],
        )
    )
    return respx_mock.get(f"{BU}/bu_api/tilbud/3/tilbudfelt").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 100, "tilbudFeltTypeId": 10, "aktiv": True},
                {"id": 101, "tilbudFeltTypeId": 11, "aktiv": True},
                {"id": 102, "tilbudFeltTypeId": 12},
                {"id": 103, "tilbudFeltTypeId": 13, "aktiv": False},
            ],
        )
    )


def test_kun_aktive_felter_af_aktive_typer(bu, felter_mock):
    """A deactivated type stays in the lists, but must not be used."""
    felter = bu.tilbudsfelter.felter(3)

    assert [(f.id, f.navn, f.vaerdi_type, f.liste_id) for f in felter] == [
        (100, "Timer", "Decimal", None),
        (102, "Sagsbehandler", "Predefined", 5),
    ]
    bu.tilbudsfelter.felter(3)
    assert felter_mock.call_count == 1


def test_felt_paa_navn(bu, felter_mock):
    """Fields are found by name, since ids differ between environments."""
    assert bu.tilbudsfelter.felt(3, " timer ").id == 100
    assert bu.tilbudsfelter.felt(3, "Visiteret") is None


def test_find_mulighed_foretraekker_aktiv(respx_mock, bu):
    """A list keeps deactivated duplicates; the active one wins."""
    respx_mock.get(f"{BU}/bu_api/tilbudfeltvaerdiliste/5/tilbudfeltvaerdilistemulighed").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "vaerdiMulighed": "Skole A", "aktiv": False},
                {"id": 2, "vaerdiMulighed": "Skole A", "aktiv": True},
            ],
        )
    )

    assert bu.tilbudsfelter.find_mulighed(5, "skole a")["id"] == 2
    assert bu.tilbudsfelter.find_mulighed(5, "Skole B") is None


def test_eksterne_noegler(respx_mock, bu):
    """Option id to external key, lower case, without empty keys."""
    respx_mock.get(f"{BU}/bu_api/externalreference/tilbudfeltvaerdilistemulighed").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"tilbudFeltVaerdiListeMulighedId": 1, "externalKey": "AZ12345"},
                {"tilbudFeltVaerdiListeMulighedId": 2, "externalKey": ""},
            ],
        )
    )

    assert bu.tilbudsfelter.eksterne_noegler() == {1: "az12345"}


@pytest.mark.parametrize(
    ("type_", "vaerdi", "forventet"),
    [
        ("Datetime", date(2024, 5, 20), "2024-05-20T00:00:00"),
        ("Datetime", "2024-05-20", "2024-05-20T00:00:00"),
        ("Decimal", Decimal("7.50"), "7.5"),
        ("Decimal", "7,5", "7.5"),
        ("Int", 3, "3"),
        ("Int", "3.0", "3"),
        ("FreeText", "Fri tekst", "Fri tekst"),
    ],
)
def test_vaerdi_pr_type(bu, type_, vaerdi, forventet):
    """Each type gets the text form the API takes."""
    felt = Tilbudsfelt(id=9, navn="F", vaerdi_type=type_)

    assert bu.tilbudsfelter.vaerdi(felt, vaerdi) == {"tilbudFeltId": 9, "vaerdi": forventet}


def test_listefelt_tager_mulighedens_id(bu):
    """Free text in a list field gives 500 — so only an option id is accepted."""
    felt = Tilbudsfelt(id=9, navn="Skole", vaerdi_type="Predefined", liste_id=5)

    assert bu.tilbudsfelter.vaerdi(felt, mulighed_id=2) == {
        "tilbudFeltId": 9,
        "tilbudFeltVaerdiListeMulighedId": 2,
    }
    with pytest.raises(SbsysValidationError, match="mulighed_id"):
        bu.tilbudsfelter.vaerdi(felt, "Skole A")


@pytest.mark.parametrize(
    ("type_", "vaerdi"),
    [("Int", "2.5"), ("Decimal", "mange"), ("Datetime", "i går"), ("Decimal", date(2024, 1, 1))],
)
def test_vaerdi_der_ikke_passer_afvises(bu, type_, vaerdi):
    """A value that does not fit is refused before SBSYS sees it."""
    with pytest.raises(SbsysValidationError):
        bu.tilbudsfelter.vaerdi(Tilbudsfelt(id=9, navn="F", vaerdi_type=type_), vaerdi)
