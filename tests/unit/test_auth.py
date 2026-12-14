# tests/unit/test_auth.py
"""Token handling: caching, refresh, and the retry on a rejected token."""

from __future__ import annotations

import httpx
import pytest
import respx

from sbsys import SbsysAuthError, SbsysClient, SbsysSettings
from tests.conftest import BASE_URL, TOKEN_URL


@respx.mock
def test_token_hentes_en_gang_og_genbruges(settings):
    """Two requests share one token — the cache actually caches."""
    token = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "abc", "expires_in": 3600})
    )
    respx.get(f"{BASE_URL}/api/sag/1").mock(
        return_value=httpx.Response(200, json={"Id": 1, "SagsTitel": "Test"})
    )
    respx.get(f"{BASE_URL}/api/sag/2").mock(
        return_value=httpx.Response(200, json={"Id": 2, "SagsTitel": "Test"})
    )

    with SbsysClient(settings) as client:
        client.sager.hent(1)
        client.sager.hent(2)

    assert token.call_count == 1


@respx.mock
def test_token_sendes_som_bearer(settings):
    """The token is attached as an Authorization: Bearer header."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "abc", "expires_in": 3600})
    )
    route = respx.get(f"{BASE_URL}/api/sag/1").mock(
        return_value=httpx.Response(200, json={"Id": 1})
    )

    with SbsysClient(settings) as client:
        client.sager.hent(1)

    assert route.calls.last.request.headers["Authorization"] == "Bearer abc"


@respx.mock
def test_401_udloeser_fornyelse_og_gentagelse(settings):
    """A rejected token is refreshed once and the request replayed with the new one."""
    respx.post(TOKEN_URL).mock(
        side_effect=[
            httpx.Response(200, json={"access_token": "gammel", "expires_in": 3600}),
            httpx.Response(200, json={"access_token": "ny", "expires_in": 3600}),
        ]
    )
    route = respx.get(f"{BASE_URL}/api/sag/1").mock(
        side_effect=[
            httpx.Response(401, json={"error": "expired"}),
            httpx.Response(200, json={"Id": 1, "SagsTitel": "Test"}),
        ]
    )

    with SbsysClient(settings) as client:
        sag = client.sager.hent(1)

    assert sag.id == 1
    assert route.call_count == 2
    assert route.calls[-1].request.headers["Authorization"] == "Bearer ny"


@respx.mock
def test_fejlende_token_giver_authfejl(settings):
    """A failing token endpoint surfaces as SbsysAuthError, not as an httpx error."""
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, text="invalid_grant"))

    with SbsysClient(settings) as client, pytest.raises(SbsysAuthError):
        client.sager.hent(1)


def _settings(**overrides: object) -> SbsysSettings:
    """Settings for the auth tests, ignoring any local ``.env``.

    Returns:
        The settings.
    """
    values: dict[str, object] = {
        "base_url": BASE_URL,
        "token_url": TOKEN_URL,
        "client_id": "c",
        "_env_file": None,
    }
    values.update(overrides)
    return SbsysSettings(**values)


@respx.mock
def test_password_grant_formular():
    """The password grant sends the user, the client and its secret."""
    token = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(f"{BASE_URL}/api/sag/1").mock(return_value=httpx.Response(200, json={"Id": 1}))

    with SbsysClient(_settings(client_secret="s", username="u", password="p")) as client:
        client.sager.hent(1)

    form = dict(httpx.QueryParams(token.calls.last.request.content.decode()))
    assert form == {
        "grant_type": "password",
        "client_id": "c",
        "client_secret": "s",
        "username": "u",
        "password": "p",
    }


@respx.mock
def test_client_credentials_formular():
    """Without a user, the client authenticates as itself, with an optional scope."""
    token = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(f"{BASE_URL}/api/sag/1").mock(return_value=httpx.Response(200, json={"Id": 1}))

    settings = _settings(client_secret="s", scope="sbsys")
    assert settings.auth_mode == "client_credentials"
    with SbsysClient(settings) as client:
        client.sager.hent(1)

    form = dict(httpx.QueryParams(token.calls.last.request.content.decode()))
    assert form == {
        "grant_type": "client_credentials",
        "client_id": "c",
        "client_secret": "s",
        "scope": "sbsys",
    }


@respx.mock
def test_statisk_token_rammer_aldrig_token_endpointet():
    """A fixed token is sent as-is, and a 401 is final rather than refreshed."""
    token = respx.post(TOKEN_URL)
    route = respx.get(f"{BASE_URL}/api/sag/1").mock(return_value=httpx.Response(401))

    settings = SbsysSettings(base_url=BASE_URL, token="fast", _env_file=None)
    with SbsysClient(settings) as client, pytest.raises(SbsysAuthError):
        client.sager.hent(1)

    assert token.call_count == 0
    assert route.call_count == 1
    assert route.calls.last.request.headers["Authorization"] == "Bearer fast"


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"client_id": None}, "client_id"),
        ({"username": "u"}, "username and password"),
        ({}, "client_secret"),
    ],
)
def test_ufuldstaendige_credentials_afvises_ved_opstart(values, message):
    """Incomplete credentials fail when the settings are built, not at the first call."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as exc:
        _settings(**values)

    assert message in str(exc.value)
