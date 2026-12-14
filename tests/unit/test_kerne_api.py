"""Core API: the paths, bodies and answers the GO conversion verified."""

from __future__ import annotations

import json
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from typing import Any

import httpx
import pytest
import respx

from sbsys import (
    PartType,
    SbsysAPIError,
    SbsysClient,
    SbsysEncryptedMailError,
    SbsysNotFoundError,
    SbsysSettings,
    SbsysValidationError,
)
from tests.conftest import BASE_URL, TOKEN_URL

SBSIP = "https://sbsip.test.local"


def _multipart(request: httpx.Request) -> dict[str, Any]:
    """Split a multipart request into its parts.

    Returns:
        ``json`` as the decoded metadata, and ``file`` as
        ``(file name, bytes, content type)``.
    """
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=policy.default).parsebytes(head + request.content)
    parts: dict[str, Any] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name == "json":
            parts["json"] = json.loads(part.get_content())
        else:
            parts[str(name)] = (
                part.get_filename(),
                part.get_payload(decode=True),
                part.get_content_type(),
            )
    return parts


def _body(route: respx.Route) -> Any:
    """The JSON body of the route's last request.

    Returns:
        The decoded body.
    """
    return json.loads(route.calls.last.request.content)


# --- sager ----------------------------------------------------------------


def test_opret_fra_skabelon_med_alle_felter(respx_mock, client):
    """Unit, KLE, facet and extra parties go in the creation body."""
    route = respx_mock.post(f"{BASE_URL}/api/sag/template").mock(
        return_value=httpx.Response(200, json={"Id": 5, "Nummer": "17.01.05-G01-1-26"})
    )

    sag = client.sager.opret_fra_skabelon(
        titel="T",
        skabelon_id=3,
        sagsbehandler_id=7,
        part_id=11,
        ansaettelsessted_id=42,
        emneplan_nummer="17.01.05",
        facet="G01",
        ekstra_parter=[(12, PartType.FIRMA)],
    )

    assert sag.nummer == "17.01.05-G01-1-26"
    assert _body(route) == {
        "SagsTitel": "T",
        "SkabelonId": 3,
        "SagsBehandlerID": 7,
        "PrimaryPart": {"PartId": 11, "PartType": "Person"},
        "Parts": [{"PartId": 11, "PartType": "Person"}, {"PartId": 12, "PartType": "Firma"}],
        "Ansaettelsessted": {"Id": 42},
        "EmneplanNummer": "17.01.05",
        "Facet": "G01",
    }


def test_opret_uden_part(respx_mock, client):
    """A subject case can be created without a party."""
    route = respx_mock.post(f"{BASE_URL}/api/sag/template").mock(
        return_value=httpx.Response(200, json={"Id": 5})
    )

    client.sager.opret_fra_skabelon(titel="Emne", skabelon_id=3, sagsbehandler_id=7)

    assert _body(route) == {"SagsTitel": "Emne", "SkabelonId": 3, "SagsBehandlerID": 7}


def test_soeg_paa_cpr_med_skabeloner(respx_mock, client):
    """SBSYS filters on the templates itself."""
    route = respx_mock.post(f"{BASE_URL}/api/sag/search").mock(
        return_value=httpx.Response(200, json={"Results": []})
    )

    list(client.sager.soeg_paa_cpr("0101011234", skabelon_ider=[1, 3]))

    body = _body(route)
    assert body["PrimaerPerson"] == {"CprNummer": "010101-1234"}
    assert body["SagsSkabeloner"] == [1, 3]


def test_saet_status(respx_mock, client):
    """Status is set with its own PUT, ID with a capital D."""
    route = respx_mock.put(f"{BASE_URL}/api/sag/5/status").mock(return_value=httpx.Response(204))

    client.sager.saet_status(5, 9, "Afsluttet i GO")

    assert _body(route) == {"SagsStatusID": 9, "Kommentar": "Afsluttet i GO"}


def test_saet_kommentar_sender_hele_sagen(respx_mock, client):
    """The comment goes back inside the whole case."""
    respx_mock.get(f"{BASE_URL}/api/sag/5").mock(
        return_value=httpx.Response(200, json={"Id": 5, "SagsTitel": "T", "Kommentar": None})
    )
    put = respx_mock.put(f"{BASE_URL}/api/sag/5").mock(return_value=httpx.Response(200, json={}))

    assert client.sager.saet_kommentar(5, "GO-sag 123") is True
    assert _body(put) == {"Id": 5, "SagsTitel": "T", "Kommentar": "GO-sag 123"}


def test_saet_kommentar_sender_intet_naar_den_staar_der(respx_mock, client):
    """A rerun sends nothing; whitespace differences do not count."""
    respx_mock.get(f"{BASE_URL}/api/sag/5").mock(
        return_value=httpx.Response(200, json={"Id": 5, "Kommentar": "GO-sag\r\n123 "})
    )
    put = respx_mock.put(f"{BASE_URL}/api/sag/5")

    assert client.sager.saet_kommentar(5, "GO-sag\n123") is False
    assert put.call_count == 0


def test_tilfoej_til_adgangsliste_bevarer_alt(respx_mock, client):
    """New users are added; groups, existing users and unknown fields are kept."""
    liste = {
        "Id": 2611,
        "Brugere": [{"Id": 1396, "Navn": "A"}],
        "Sikkerhedsgrupper": [{"Id": 5039}],
        "Noget": "andet",
    }
    respx_mock.get(f"{BASE_URL}/api/sag/1/securityset").mock(
        return_value=httpx.Response(200, json=liste)
    )
    put = respx_mock.put(f"{BASE_URL}/api/sag/1/securityset").mock(return_value=httpx.Response(204))

    assert client.sager.tilfoej_til_adgangsliste(1, [1459, 1396, 1459]) == [1459]
    assert _body(put) == {**liste, "Brugere": [{"Id": 1396, "Navn": "A"}, {"Id": 1459}]}


def test_tilfoej_til_adgangsliste_uden_nye_sender_intet(respx_mock, client):
    """Everyone already there means no PUT — safe to repeat."""
    respx_mock.get(f"{BASE_URL}/api/sag/1/securityset").mock(
        return_value=httpx.Response(200, json={"Brugere": [{"Id": 1459}]})
    )
    put = respx_mock.put(f"{BASE_URL}/api/sag/1/securityset")

    assert client.sager.tilfoej_til_adgangsliste(1, [1459]) == []
    assert put.call_count == 0


def test_hent_delforloeb(respx_mock, client):
    """Delforløb come with ID in capitals."""
    respx_mock.get(f"{BASE_URL}/api/sag/437/delforloeb").mock(
        return_value=httpx.Response(200, json=[{"ID": 1729, "Titel": "Pædagogiske tiltag"}])
    )

    [d] = client.sager.hent_delforloeb(437)

    assert (d.id, d.titel) == (1729, "Pædagogiske tiltag")


# --- parter ---------------------------------------------------------------


@pytest.mark.parametrize(
    "svar",
    [
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"Results": []}),
        httpx.Response(204),
        httpx.Response(404),
    ],
)
def test_find_person_giver_none(respx_mock, client, svar):
    """Every way SBSYS says 'no such person' becomes None."""
    respx_mock.post(f"{BASE_URL}/api/person/search").mock(return_value=svar)

    assert client.parter.find_person("010101-1234") is None


@pytest.mark.parametrize(
    "krop", [[{"Id": 8, "CprNummer": "010101-1234"}], {"Results": [{"Id": 8}]}]
)
def test_find_person_liste_eller_side(respx_mock, client, krop):
    """A bare list and a page of results both work."""
    route = respx_mock.post(f"{BASE_URL}/api/person/search").mock(
        return_value=httpx.Response(200, json=krop)
    )

    assert client.parter.find_person("0101011234").id == 8
    assert _body(route) == {"CprNummer": "010101-1234"}


def test_find_firma(respx_mock, client):
    """Companies are searched on CvrNummer."""
    route = respx_mock.post(f"{BASE_URL}/api/firma/search").mock(
        return_value=httpx.Response(200, json=[{"Id": 3}])
    )

    assert client.parter.find_firma(" 12345678 ").id == 3
    assert _body(route) == {"CvrNummer": "12345678"}


@pytest.fixture
def sbsip_client(token_route):
    """A client with the SBSIP gateway configured.

    Yields:
        The client.
    """
    settings = SbsysSettings(
        base_url=BASE_URL,
        token_url=TOKEN_URL,
        client_id="c",
        client_secret="s",
        username="u",
        password="p",
        sbsip_base_url=SBSIP,
        max_retries=1,
        _env_file=None,
    )
    with SbsysClient(settings) as c:
        yield c


def test_sbsip_opretter_person(respx_mock, sbsip_client):
    """The gateway answers with a list; the id is in it."""
    route = respx_mock.put(f"{SBSIP}/resources/person/sbsys").mock(
        return_value=httpx.Response(200, json=[{"Id": 77, "CprNummer": "010101-1234"}])
    )

    person = sbsip_client.parter.opret_person_via_sbsip("0101011234", afsender="test")

    assert (person.part_id, person.cpr_nummer, person.cpr_skiftet) == (77, "010101-1234", False)
    assert _body(route) == {
        "cpr": "010101-1234",
        "externalSourceName": "test",
        "createIfNotExists": True,
    }


def test_sbsip_nyt_cpr_nummer(respx_mock, sbsip_client):
    """A person with a new CPR number comes back under it, flagged."""
    respx_mock.put(f"{SBSIP}/resources/person/sbsys").mock(
        return_value=httpx.Response(200, json=[{"Id": 77, "CprNummer": "0101019999"}])
    )

    person = sbsip_client.parter.opret_person_via_sbsip("010101-1234", afsender="test")

    assert (person.cpr_nummer, person.cpr_skiftet) == ("010101-9999", True)


def test_sbsip_uden_id_slaar_op_paa_det_gaeldende_nummer(respx_mock, sbsip_client):
    """No id in the answer: the person is found under the number SBSYS has."""
    respx_mock.put(f"{SBSIP}/resources/person/sbsys").mock(
        return_value=httpx.Response(200, json=[{"CprNummer": "010101-9999"}])
    )
    soeg = respx_mock.post(f"{BASE_URL}/api/person/search").mock(
        return_value=httpx.Response(200, json=[{"Id": 78}])
    )

    person = sbsip_client.parter.opret_person_via_sbsip("010101-1234", afsender="test")

    assert person.part_id == 78
    assert _body(soeg) == {"CprNummer": "010101-9999"}


@pytest.mark.parametrize(("status", "fejl"), [(404, SbsysNotFoundError), (406, SbsysAPIError)])
def test_sbsip_afvisninger(respx_mock, sbsip_client, status, fejl):
    """Unknown CPR (404) and bad format (406) are errors, with the correlation id."""
    respx_mock.put(f"{SBSIP}/resources/person/sbsys").mock(return_value=httpx.Response(status))

    with pytest.raises(fejl) as exc:
        sbsip_client.parter.opret_person_via_sbsip("010101-1234", afsender="test")

    assert exc.value.status_code == status
    assert exc.value.request_id


def test_sbsip_uden_vaert(client):
    """Without the gateway configured, the error names the setting."""
    with pytest.raises(SbsysValidationError, match="SBSYS_SBSIP_BASE_URL"):
        client.parter.opret_person_via_sbsip("010101-1234", afsender="test")


# --- dokumenter og kladder ------------------------------------------------


def test_journaliser_sender_metadata_og_fil_i_et_kald(respx_mock, client):
    """Metadata as a JSON string in 'json', the file in 'file'."""
    route = respx_mock.post(f"{BASE_URL}/api/dokument/journaliser").mock(
        return_value=httpx.Response(200, json={"Id": 185, "DokumentID": 187})
    )

    reg = client.dokumenter.journaliser(
        5,
        b"%PDF",
        navn="Udtalelse",
        filnavn="udtalelse.pdf",
        mime="application/pdf",
        dokumentart_id=3,
        registreringsdato=date(2024, 5, 20),
        registreret_af_id=7,
    )

    assert (reg.id, reg.dokument_id) == (185, 187)
    dele = _multipart(route.calls.last.request)
    assert dele["json"] == {
        "SagID": 5,
        "DokumentNavn": "Udtalelse",
        "DokumentArt": {"Id": 3},
        "RegistreringsDato": "2024-05-20T00:00:00",
        "RegistreretAfID": 7,
    }
    assert dele["file"] == ("udtalelse.pdf", b"%PDF", "application/pdf")
    assert route.call_count == 1


def test_journaliser_fra_sti_og_i_delforloeb(respx_mock, client, tmp_path):
    """A path is read; a delforløb goes in the URL."""
    fil = tmp_path / "notat.docx"
    fil.write_bytes(b"docx")
    route = respx_mock.post(f"{BASE_URL}/api/dokument/journaliser/1729").mock(
        return_value=httpx.Response(200, json={"Id": 1})
    )

    client.dokumenter.journaliser(5, fil, navn="Notat", delforloeb_id=1729)

    assert _multipart(route.calls.last.request)["file"][:2] == ("notat.docx", b"docx")


def test_journaliser_bytes_kraever_filnavn(client):
    """Bytes alone do not say what the file is called."""
    with pytest.raises(SbsysValidationError):
        client.dokumenter.journaliser(5, b"x", navn="N")


def test_krypteret_mail_faar_sin_egen_fejl(respx_mock, client):
    """SBSYS' refusal to journalise an encrypted mail is recognisable."""
    respx_mock.post(f"{BASE_URL}/api/dokument/journaliser").mock(
        return_value=httpx.Response(
            400, json={"Message": "En krypteret mail kan ikke journaliseres"}
        )
    )

    with pytest.raises(SbsysEncryptedMailError) as exc:
        client.dokumenter.journaliser(5, b"x", navn="Mail", filnavn="m.msg")

    assert exc.value.status_code == 400


def test_kladde_faar_filnavn_og_endelse(respx_mock, client):
    """A draft names its file and extension as fields of their own."""
    route = respx_mock.post(f"{BASE_URL}/api/kladde").mock(
        return_value=httpx.Response(200, json={"ID": 183, "KladdeID": 199})
    )

    reg = client.kladder.opret(5, b"x", navn="Udkast", filnavn="Udkast.DOCX", beskrivelse="B")

    assert (reg.id, reg.kladde_id) == (183, 199)
    assert _multipart(route.calls.last.request)["json"] == {
        "SagID": 5,
        "Navn": "Udkast",
        "Filnavn": "Udkast.DOCX",
        "Filendelse": "docx",
        "Beskrivelse": "B",
    }


def test_kladde_tilknyttes_delforloeb(respx_mock, client):
    """The link takes the draft's registration id."""
    route = respx_mock.post(f"{BASE_URL}/api/delforloeb/1729/kladde").mock(
        return_value=httpx.Response(204)
    )

    client.kladder.tilknyt_delforloeb(1729, 183)

    assert _body(route) == {"KladdeRegistreringId": 183}


def test_kladde_soegning_pages(respx_mock, client):
    """Draft search pages like case search, list or page answer alike."""
    route = respx_mock.post(f"{BASE_URL}/api/kladde/search").mock(
        return_value=httpx.Response(200, json=[{"ID": 1}, {"ID": 2}])
    )

    assert [k["ID"] for k in client.kladder.soeg({"SagID": 5}, side_stoerrelse=10)] == [1, 2]
    assert _body(route) == {"SagID": 5, "PageNumber": 1, "PageSize": 10}


# --- journalnotater -------------------------------------------------------


def test_notat_med_kontakttidspunkt(respx_mock, client):
    """A migrated note keeps when the contact happened."""
    route = respx_mock.post(f"{BASE_URL}/api/journalarknote/create").mock(
        return_value=httpx.Response(200, json={"Id": 1})
    )

    client.journalnotater.opret(5, "T", "N", kontakt_tidspunkt=datetime(2023, 1, 2, 9, 30))

    assert _body(route)["KontaktTidspunkt"] == "2023-01-02T09:30:00"


# --- opslag ---------------------------------------------------------------


@pytest.mark.parametrize("logon", ["AAK\\AZ12345", "az12345@aarhus.dk", " AZ12345 "])
def test_bruger_for_logon_normaliserer(respx_mock, client, logon):
    """Every form of the login finds the user; substring hits do not count."""
    route = respx_mock.post(f"{BASE_URL}/api/bruger/search").mock(
        return_value=httpx.Response(
            200, json=[{"Id": 1, "LogonId": "az123456"}, {"Id": 2, "LogonId": "AZ12345"}]
        )
    )

    assert client.opslag.bruger_for_logon(logon).id == 2
    assert _body(route) == {"LogonId": "az12345"}


def test_bruger_for_logon_husker_ogsaa_ikke_fundet(respx_mock, client):
    """'Not found' is remembered too, so it costs one request."""
    route = respx_mock.post(f"{BASE_URL}/api/bruger/search").mock(
        return_value=httpx.Response(200, json=[])
    )

    assert client.opslag.bruger_for_logon("az1") is None
    assert client.opslag.bruger_for_logon("AZ1") is None
    assert route.call_count == 1


def test_bruger_for_logon_to_praecise_traef_er_intet(respx_mock, client):
    """Two exact matches would be a guess."""
    respx_mock.post(f"{BASE_URL}/api/bruger/search").mock(
        return_value=httpx.Response(
            200, json=[{"Id": 1, "LogonId": "az1"}, {"Id": 2, "LogonId": "AZ1"}]
        )
    )

    assert client.opslag.bruger_for_logon("az1") is None


def test_egen_bruger_paa_login_foer_me(respx_mock, client):
    """The configured login is looked up; /me is not needed."""
    respx_mock.post(f"{BASE_URL}/api/bruger/search").mock(
        return_value=httpx.Response(200, json=[{"Id": 9, "LogonId": "test-user"}])
    )
    me = respx_mock.get(f"{BASE_URL}/api/bruger/me")

    assert client.opslag.egen_bruger().id == 9
    assert me.call_count == 0


def test_egen_bruger_falder_tilbage_paa_me(respx_mock, client):
    """When the login gives no single match, SBSYS is asked who we are."""
    respx_mock.post(f"{BASE_URL}/api/bruger/search").mock(return_value=httpx.Response(200, json=[]))
    respx_mock.get(f"{BASE_URL}/api/bruger/me").mock(
        return_value=httpx.Response(200, json={"Id": 4})
    )

    assert client.opslag.egen_bruger().id == 4


@pytest.mark.parametrize(
    ("metode", "sti"),
    [("afdelinger", "/api/ansaettelsessted/alle"), ("dokumentarter", "/api/dokumentarter/alle")],
)
def test_lister(respx_mock, client, metode, sti):
    """Units and document types come back raw."""
    respx_mock.get(f"{BASE_URL}{sti}").mock(
        return_value=httpx.Response(200, json=[{"Id": 1, "Navn": "X"}])
    )

    assert getattr(client.opslag, metode)() == [{"Id": 1, "Navn": "X"}]
