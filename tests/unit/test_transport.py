"""Transport behaviour: correlation ids, hooks, retries, throttling, failures."""

from __future__ import annotations

import ssl

import httpx
import pytest
import respx

from sbsys import (
    CallRecord,
    SbsysCertificateError,
    SbsysClient,
    SbsysConnectionError,
    SbsysDNSError,
    SbsysNotFoundError,
    SbsysServerError,
    SbsysSettings,
    SbsysUnavailableError,
)
from sbsys._transport.http import MAX_RETRY_AFTER, _parse_retry_after
from sbsys._transport.ratelimit import RateLimiter
from tests.conftest import BASE_URL, TOKEN_URL

SAG = f"{BASE_URL}/api/sag/1"


def _settings(**overrides) -> SbsysSettings:
    """Settings for the mocked hosts, with overrides.

    Returns:
        Settings that ignore any ``.env`` on the machine running the tests.
    """
    values = {
        "base_url": BASE_URL,
        "token_url": TOKEN_URL,
        "client_id": "test-client",
        "client_secret": "test-secret",
        "username": "test-user",
        "password": "test-password",
        "max_retries": 2,
        "_env_file": None,
    }
    values.update(overrides)
    return SbsysSettings(**values)


@pytest.fixture
def sleeps(client) -> list[float]:
    """Record the waits between retries instead of sleeping.

    Returns:
        The list the waits are appended to.
    """
    recorded: list[float] = []
    client._transport._sleep = recorded.append
    return recorded


# --- correlation id and headers ------------------------------------------


def test_korrelations_id_sendes_som_header(respx_mock, client):
    """Every request carries X-Correlation-Id, so SBSYS can find it in its logs."""
    route = respx_mock.get(SAG).mock(return_value=httpx.Response(200, json={"Id": 1}))

    client.sager.hent(1)

    assert route.calls.last.request.headers["X-Correlation-Id"].startswith("sbsys-client-")


def test_samme_korrelations_id_paa_alle_forsoeg(respx_mock, client, sleeps):
    """A retried request keeps its id, so the attempts can be tied together."""
    route = respx_mock.get(SAG).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={"Id": 1})]
    )

    client.sager.hent(1)

    ids = {c.request.headers["X-Correlation-Id"] for c in route.calls}
    assert len(ids) == 1


def test_korrelations_id_staar_paa_fejlen(respx_mock, client):
    """The id on the exception is the one SBSYS received."""
    route = respx_mock.get(SAG).mock(return_value=httpx.Response(404))

    with pytest.raises(SbsysNotFoundError) as exc:
        client.sager.hent(1)

    assert exc.value.request_id == route.calls.last.request.headers["X-Correlation-Id"]


@respx.mock
def test_praefiks_og_user_agent_kan_saettes():
    """Each project can name its own calls."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    route = respx.get(SAG).mock(return_value=httpx.Response(200, json={"Id": 1}))

    with SbsysClient(_settings(correlation_prefix="mbu-konv", user_agent="konv/1")) as c:
        c.sager.hent(1)

    headers = route.calls.last.request.headers
    assert headers["X-Correlation-Id"].startswith("mbu-konv-")
    assert headers["User-Agent"] == "konv/1"


# --- on_call hook ---------------------------------------------------------


@respx.mock
def test_on_call_faar_et_record_pr_forsoeg():
    """The hook sees every attempt, with status, attempt number and the shared id."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(SAG).mock(side_effect=[httpx.Response(500), httpx.Response(200, json={"Id": 1})])
    records: list[CallRecord] = []

    with SbsysClient(_settings(), on_call=records.append) as c:
        c._transport._sleep = lambda _: None
        c.sager.hent(1)

    assert [(r.status_code, r.attempt) for r in records] == [(500, 1), (200, 2)]
    assert records[0].request_id == records[1].request_id
    assert records[0].method == "GET"
    assert records[0].path == "/api/sag/1"
    assert records[0].host == BASE_URL
    assert records[0].duration_ms >= 0


@respx.mock
def test_on_call_der_fejler_vaelter_ikke_kaldet():
    """An observer must never break the request it observes."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(SAG).mock(return_value=httpx.Response(200, json={"Id": 1}))

    def hook(_: CallRecord) -> None:
        raise RuntimeError("database down")

    with SbsysClient(_settings(), on_call=hook) as c:
        assert c.sager.hent(1).id == 1


# --- Retry-After and accept ----------------------------------------------


def test_retry_after_overholdes(respx_mock, client, sleeps):
    """SBSYS' own Retry-After decides the wait, not our backoff."""
    respx_mock.get(SAG).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json={"Id": 1}),
        ]
    )

    client.sager.hent(1)

    assert sleeps == [7.0]


def test_retry_after_har_et_loft(respx_mock, client, sleeps):
    """A server asking for an hour does not get to park the job for an hour."""
    respx_mock.get(SAG).mock(
        side_effect=[
            httpx.Response(503, headers={"Retry-After": "3600"}),
            httpx.Response(200, json={"Id": 1}),
        ]
    )

    client.sager.hent(1)

    assert sleeps == [MAX_RETRY_AFTER]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), ("", None), ("5", 5.0), ("-3", 0.0), ("not a date", None)],
)
def test_parse_retry_after(value, expected):
    """Seconds are read as-is; garbage is ignored rather than trusted."""
    assert _parse_retry_after(value) == expected


def test_parse_retry_after_dato_i_fortiden():
    """An HTTP date in the past means no wait."""
    assert _parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0


def test_accept_returnerer_i_stedet_for_at_rejse(respx_mock, client):
    """A status listed in accept is an answer, not an error."""
    respx_mock.post(f"{BASE_URL}/api/person/search").mock(return_value=httpx.Response(404))

    response = client._transport.request("POST", "/api/person/search", accept=(404,))

    assert response.status_code == 404


# --- network errors -------------------------------------------------------


def test_dns_fejl_genforsoeges_ikke(respx_mock, client, sleeps):
    """A host name that does not resolve fails at once, with a pointer to the setting."""
    route = respx_mock.get(SAG).mock(
        side_effect=httpx.ConnectError("[Errno -2] Name or service not known")
    )

    with pytest.raises(SbsysDNSError) as exc:
        client.sager.hent(1)

    assert route.call_count == 1
    assert sleeps == []
    assert BASE_URL in str(exc.value)


def test_certifikatfejl_genforsoeges_ikke(respx_mock, client, sleeps):
    """An untrusted certificate fails at once, and says what to do about it."""
    route = respx_mock.get(SAG).mock(
        side_effect=httpx.ConnectError(
            "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
            "unable to get local issuer certificate"
        )
    )

    with pytest.raises(SbsysCertificateError) as exc:
        client.sager.hent(1)

    assert route.call_count == 1
    assert "SBSYS_VERIFY=system" in str(exc.value)


def test_netvaerksfejl_genforsoeges_og_er_stadig_en_httpx_fejl(respx_mock, client, sleeps):
    """A dropped connection is retried, and old `except httpx.TransportError` still catches it."""
    route = respx_mock.get(SAG).mock(side_effect=httpx.ReadTimeout("timed out"))

    with pytest.raises(httpx.TransportError) as exc:
        client.sager.hent(1)

    assert isinstance(exc.value, SbsysConnectionError)
    assert route.call_count == 2
    assert exc.value.request_id


# --- consecutive failures -------------------------------------------------


@respx.mock
def test_for_mange_fejl_i_traek_giver_unavailable():
    """After the limit, the job is told SBSYS is down, not just that one call failed."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(SAG).mock(return_value=httpx.Response(500))

    with SbsysClient(_settings(max_retries=1, max_consecutive_failures=2)) as c:
        with pytest.raises(SbsysServerError):
            c.sager.hent(1)
        with pytest.raises(SbsysUnavailableError) as exc:
            c.sager.hent(1)

    assert exc.value.failures == 2
    assert isinstance(exc.value.__cause__, SbsysServerError)


@respx.mock
def test_et_svar_nulstiller_taelleren():
    """A 4xx shows SBSYS is up, so the count starts over."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    )
    respx.get(SAG).mock(side_effect=[httpx.Response(500), httpx.Response(404), httpx.Response(500)])

    with SbsysClient(_settings(max_retries=1, max_consecutive_failures=2)) as c:
        for forventet in (SbsysServerError, SbsysNotFoundError, SbsysServerError):
            with pytest.raises(forventet):
                c.sager.hent(1)


def test_unavailable_er_ikke_en_serverfejl():
    """A handler that skips one failed item must not swallow 'SBSYS is down'."""
    assert not issubclass(SbsysUnavailableError, SbsysServerError)


# --- rate limiting --------------------------------------------------------


def test_hastighedsbegraensning_spreder_kaldene():
    """Requests are spaced 1/rate apart; the first goes at once."""
    now = [100.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(4.0, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.wait()

    assert slept == [0.25, 0.25]


def test_hastighedsbegraensning_slaaet_fra():
    """Rate 0 never waits."""
    limiter = RateLimiter(0, clock=lambda: 0.0, sleep=lambda _: pytest.fail("slept"))
    limiter.wait()
    limiter.wait()


# --- TLS verification -----------------------------------------------------


def test_verify_system_bruger_certifikatlageret():
    """``system`` becomes an SSL context backed by the OS certificate store."""
    settings = _settings(verify="System")

    assert settings.verify == "system"
    assert isinstance(settings.httpx_verify(), ssl.SSLContext)


def test_verify_sti_sendes_uaendret():
    """A CA bundle path is passed through for httpx to load."""
    assert _settings(verify="/etc/ssl/ca.pem").httpx_verify() == "/etc/ssl/ca.pem"
