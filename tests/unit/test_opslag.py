# tests/unit/test_opslag.py
"""The lookup resource: paths and response shapes."""

from __future__ import annotations

import httpx

from tests.conftest import BASE_URL


def test_sagsskabeloner_bruger_verificeret_sti(respx_mock, client):
    """Templates are listed from /api/sagsskabelon, as the instance documents it."""
    respx_mock.get(f"{BASE_URL}/api/sagsskabelon").mock(
        return_value=httpx.Response(200, json=[{"Id": 332, "Navn": "Underretning"}])
    )

    assert client.opslag.sagsskabeloner() == [{"Id": 332, "Navn": "Underretning"}]


def test_sagsskabelon_bruger_verificeret_sti(respx_mock, client):
    """One template is fetched from /api/sagsskabelon/{id}."""
    respx_mock.get(f"{BASE_URL}/api/sagsskabelon/332").mock(
        return_value=httpx.Response(200, json={"Id": 332, "Navn": "Underretning"})
    )

    assert client.opslag.sagsskabelon(332) == {"Id": 332, "Navn": "Underretning"}


def test_brugerinformation_giver_sikkerhedsgrupper(respx_mock, client):
    """The user and their security groups come from /api/bruger/information.

    The login is normalised first.
    """
    route = respx_mock.get(f"{BASE_URL}/api/bruger/information").mock(
        return_value=httpx.Response(
            200,
            json={
                "Id": 7,
                "Uuid": "00000000-0000-0000-0000-000000000007",
                "LogonId": "az12345",
                "Navn": "Sagsbehandler",
                "ErAktiv": True,
                "ErSystemBruger": False,
                "AnsaettelsesstedID": 3,
                "SikkerhedsgruppeIds": [11, 12],
            },
        )
    )
    info = client.opslag.brugerinformation("AAK\\AZ12345")

    assert info is not None
    assert (info.id, info.logon_id, info.er_aktiv) == (7, "az12345", True)
    assert info.ansaettelsessted_id == 3
    assert info.sikkerhedsgruppe_ids == [11, 12]
    assert route.calls.last.request.url.params["logonid"] == "az12345"


def test_brugerinformation_ukendt_bruger_er_none(respx_mock, client):
    """A login SBSYS does not know gives None, not an exception."""
    respx_mock.get(f"{BASE_URL}/api/bruger/information").mock(
        return_value=httpx.Response(404, json={"Message": "Not found"})
    )

    assert client.opslag.brugerinformation("az00000") is None
    assert client.opslag.brugerinformation("  ") is None


def test_brugerinformation_caches_ikke(respx_mock, client):
    """Group membership changes, so every call asks SBSYS again."""
    route = respx_mock.get(f"{BASE_URL}/api/bruger/information").mock(
        side_effect=[
            httpx.Response(200, json={"Id": 7, "SikkerhedsgruppeIds": [11]}),
            httpx.Response(200, json={"Id": 7, "SikkerhedsgruppeIds": [11, 12]}),
        ]
    )

    assert client.opslag.brugerinformation("az12345").sikkerhedsgruppe_ids == [11]
    assert client.opslag.brugerinformation("az12345").sikkerhedsgruppe_ids == [11, 12]
    assert route.call_count == 2
