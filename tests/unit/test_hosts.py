"""The Børn og Unge API and the SBSIP gateway, sharing the web API's token."""

from __future__ import annotations

import httpx
import pytest
import respx

from sbsys import CallRecord, SbsysClient, SbsysSettings, SbsysValidationError
from tests.conftest import BASE_URL, TOKEN_URL

BU = "https://bu.test.local"
SBSIP = "https://sbsip.test.local"


def _settings(**overrides) -> SbsysSettings:
    """Settings with both extra hosts configured.

    Returns:
        Settings that ignore any ``.env`` on the machine running the tests.
    """
    values = {
        "base_url": BASE_URL,
        "token_url": TOKEN_URL,
        "client_id": "c",
        "client_secret": "s",
        "username": "u",
        "password": "p",
        "bu_base_url": BU,
        "sbsip_base_url": SBSIP,
        "_env_file": None,
    }
    values.update(overrides)
    return SbsysSettings(**values)


@pytest.mark.parametrize("url", [BU, f"{BU}/", f"{BU}/bu_api", f"{BU}/BU_API/"])
def test_bu_vaert_normaliseres(url):
    """A URL ending in /bu_api would double the prefix and 404 on every call."""
    assert _settings(bu_base_url=url).bu_base_url == BU


@respx.mock
def test_vaerterne_deler_et_token():
    """One login serves all three hosts."""
    token = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "delt", "expires_in": 3600})
    )
    web = respx.get(f"{BASE_URL}/api/sag/1").mock(return_value=httpx.Response(200, json={"Id": 1}))
    bu = respx.get(f"{BU}/bu_api/sag/1/sag_foranstaltninger").mock(
        return_value=httpx.Response(200, json=[{"id": 9}])
    )
    sbsip = respx.put(f"{SBSIP}/resources/person/sbsys").mock(
        return_value=httpx.Response(200, json=[{"Id": 5}])
    )

    with SbsysClient(_settings()) as c:
        c.sager.hent(1)
        assert c.bu.request("GET", "/bu_api/sag/1/sag_foranstaltninger") == [{"id": 9}]
        assert c.sbsip.request("PUT", "/resources/person/sbsys", json={}) == [{"Id": 5}]

    assert token.call_count == 1
    for route in (web, bu, sbsip):
        assert route.calls.last.request.headers["Authorization"] == "Bearer delt"
        assert "X-Correlation-Id" in route.calls.last.request.headers


@respx.mock
def test_vaert_svar_med_accepteret_status():
    """response() hands back the status, for endpoints where 404 is an answer."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.put(f"{SBSIP}/resources/person/sbsys").mock(return_value=httpx.Response(404))

    with SbsysClient(_settings()) as c:
        svar = c.sbsip.response("PUT", "/resources/person/sbsys", json={}, accept=(404, 406))

    assert svar.status_code == 404


@respx.mock
def test_on_call_ser_alle_vaerter():
    """The call log covers every host, labelled with which one."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(f"{BU}/api/health").mock(return_value=httpx.Response(200, json={}))
    records: list[CallRecord] = []

    with SbsysClient(_settings(), on_call=records.append) as c:
        c.bu.request("GET", "/api/health")

    assert [r.host for r in records] == [BU]


def test_manglende_vaert_giver_klar_fejl():
    """Using a host that is not configured names the setting to fix."""
    with SbsysClient(_settings(bu_base_url=None)) as c, pytest.raises(SbsysValidationError) as exc:
        _ = c.bu

    assert "SBSYS_BU_BASE_URL" in str(exc.value)
