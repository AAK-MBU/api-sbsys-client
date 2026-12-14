# src/sbsys/config.py
"""Connection settings for the SBSYS client."""

from __future__ import annotations

import os
import ssl
from pathlib import Path
from typing import Any, Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE_VAR = "SBSYS_ENV_FILE"
"""Environment variable holding an explicit path to the ``.env`` file."""


def find_env_file() -> Path | str:
    """Locate the ``.env`` file to read settings from.

    ``SBSYS_ENV_FILE`` wins if it is set, which is how a service or scheduled
    job points at a file outside its working directory. Otherwise the current
    directory and each of its parents are searched, so running a script from a
    subdirectory of the project still finds the project's ``.env``.

    Resolved at instantiation rather than at import, so a process that changes
    directory after importing still gets the right answer.

    Returns:
        Path to the file that was found, the configured override whether or
        not it exists, or the literal ``".env"`` when nothing was found — which
        leaves pydantic-settings to report the missing fields.
    """
    override = os.environ.get(ENV_FILE_VAR)
    if override:
        return override

    current = Path.cwd().resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return ".env"


class SbsysSettings(BaseSettings):
    """Everything needed to connect to one SBSYS environment.

    Three ways to authenticate are supported, chosen by which settings are
    given (see :attr:`auth_mode`):

    * **password grant** — ``username`` and ``password``, plus the client. The
      API then acts as that named service account and respects its SBSYS
      permissions. This is what SBSYS' own web API requires.
    * **client credentials** — ``client_id`` and ``client_secret`` alone, for
      installations where the client itself carries the permissions.
    * **static token** — ``token``, for a mock server or a quick local test.

    Values are read from ``SBSYS_``-prefixed environment variables or a
    ``.env`` file, and any of them can be overridden in code. Real environment
    variables win over the file.

    The ``.env`` file is located by :func:`find_env_file`: set
    ``SBSYS_ENV_FILE`` to an absolute path, or let it be found by searching
    upwards from the working directory. Pass ``_env_file`` to override for one
    instance.

    Construct settings explicitly when a single process has to talk to more
    than one environment::

        test = SbsysSettings(base_url="https://sbsys.test.dk", ...)
        prod = SbsysSettings(base_url="https://sbsys.prod.dk", ...)

    Secrets are held as :class:`~pydantic.SecretStr`, so an accidental
    ``print`` or traceback shows ``**********`` instead of the credential.

    Attributes:
        base_url: Root URL of the SBSYS web API. A trailing slash is stripped.
        token_url: OAuth2 token endpoint. A trailing slash is stripped.
            Required unless ``token`` is set.
        client_id: OAuth2 client id. Required unless ``token`` is set.
        client_secret: OAuth2 client secret. Required for the client
            credentials grant; sent with the password grant when given.
        username: Service account user name, for the password grant.
        password: Service account password, for the password grant.
        token: A fixed bearer token. Skips the token endpoint entirely.
        scope: OAuth2 scope to request, if the identity provider wants one.
        bu_base_url: Root URL of the Børn og Unge API, a separate service on
            its own host. Paths include ``/bu_api``, so a URL ending in
            ``/bu_api`` has it stripped. Reached as ``client.bu``.
        sbsip_base_url: Root URL of the SBSIP gateway, which creates persons
            in SBSYS from the CPR register. Reached as ``client.sbsip``.
        timeout: Per-request timeout in seconds.
        max_retries: Total attempts for retryable requests. ``1`` disables
            retrying. Only ever applied to idempotent requests.
        verify: TLS verification: ``True``, ``False``, ``"system"``, or a
            path to a CA bundle. ``"system"`` uses the operating system's
            certificate store (via ``truststore``), which on a municipal
            Windows machine already holds the municipality's root CA. Never
            use ``False`` in production — every request carries personal
            data.
        token_leeway: Seconds before expiry at which the access token is
            refreshed proactively, so a token cannot expire mid-flight.
        rate_limit: Maximum requests per second, per host. ``0`` means no
            limit. SBSYS is a production system with caseworkers on it; agree
            a rate with its operators before running a batch job.
        max_consecutive_failures: Raise
            :class:`~sbsys.errors.SbsysUnavailableError` once this many
            requests in a row have failed with ``5xx``, ``429`` or a network
            error, after their retries. ``0`` turns it off.
        correlation_prefix: Prefix of the correlation id sent as
            ``X-Correlation-Id`` on every request. Give each project its own,
            so the SBSYS operators can tell whose calls they are looking at.
        user_agent: ``User-Agent`` header sent on every request.
    """

    model_config = SettingsConfigDict(
        env_prefix="SBSYS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def __init__(self, **values: Any) -> None:
        """Build the settings, discovering the ``.env`` file if none was given.

        Args:
            **values: Field values, plus any of pydantic-settings' own
                underscore-prefixed arguments such as ``_env_file``.
        """
        values.setdefault("_env_file", find_env_file())
        super().__init__(**values)

    base_url: str
    token_url: str | None = None
    client_id: str | None = None
    client_secret: SecretStr | None = None
    username: str | None = None
    password: SecretStr | None = None
    token: SecretStr | None = None
    scope: str | None = None

    bu_base_url: str | None = None
    sbsip_base_url: str | None = None

    timeout: float = 30.0
    max_retries: int = 3
    verify: bool | str = True
    token_leeway: int = 60

    rate_limit: float = 0.0
    max_consecutive_failures: int = 0
    correlation_prefix: str = "sbsys-client"
    user_agent: str = "sbsys-client"

    @field_validator("base_url", "token_url", "sbsip_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str | None) -> str | None:
        """Normalise URLs so paths can be joined without doubling slashes.

        Args:
            value: The configured URL.

        Returns:
            The URL without a trailing slash, or ``None`` when not set.
        """
        return value.strip().rstrip("/") or None if value else None

    @field_validator("bu_base_url")
    @classmethod
    def _strip_bu_api(cls, value: str | None) -> str | None:
        """Normalise the Børn og Unge host to its root.

        Every path on that service starts with ``/bu_api/``. A base URL that
        also ends in ``/bu_api`` would send requests to ``/bu_api/bu_api/…``
        and get ``404`` on every call — an easy mistake, since the service's
        documentation shows the URL with the suffix.

        Args:
            value: The configured URL.

        Returns:
            The URL without a trailing slash or ``/bu_api``, or ``None``.
        """
        if not value or not value.strip():
            return None
        value = value.strip().rstrip("/")
        if value.lower().endswith("/bu_api"):
            value = value[: -len("/bu_api")]
        return value

    @field_validator("verify", mode="before")
    @classmethod
    def _normalise_verify(cls, value: Any) -> Any:
        """Accept ``system`` in any case, so ``SBSYS_VERIFY=System`` works.

        Args:
            value: The raw setting.

        Returns:
            ``"system"`` for any spelling of it, otherwise the value unchanged.
        """
        if isinstance(value, str) and value.strip().lower() == "system":
            return "system"
        return value

    @field_validator("rate_limit", "max_consecutive_failures")
    @classmethod
    def _not_negative(cls, value: float) -> float:
        """Reject negative limits rather than guess what they mean.

        Args:
            value: The configured limit.

        Returns:
            The limit unchanged.

        Raises:
            ValueError: If the limit is negative.
        """
        if value < 0:
            raise ValueError("must be 0 (off) or positive")
        return value

    @model_validator(mode="after")
    def _check_credentials(self) -> SbsysSettings:
        """Fail at startup, not at the first request, on incomplete credentials.

        Returns:
            The settings unchanged.

        Raises:
            ValueError: If no complete way to authenticate is configured.
        """
        if self.token is not None:
            return self
        missing = [name for name in ("token_url", "client_id") if not getattr(self, name)]
        if missing:
            raise ValueError(f"missing {', '.join(missing)} (or set token)")
        if (self.username is None) != (self.password is None):
            raise ValueError("username and password must be set together")
        if self.username is None and self.client_secret is None:
            raise ValueError(
                "set username and password (password grant) "
                "or client_secret (client credentials grant)"
            )
        return self

    @property
    def auth_mode(self) -> Literal["token", "password", "client_credentials"]:
        """How the client authenticates, decided by which settings are given.

        A named user wins over the client alone: when both are present, SBSYS
        should act as the user, and the client secret goes into the password
        form as well.

        Returns:
            ``"token"``, ``"password"`` or ``"client_credentials"``.
        """
        if self.token is not None:
            return "token"
        if self.username is not None:
            return "password"
        return "client_credentials"

    def httpx_verify(self) -> bool | str | ssl.SSLContext:
        """Translate :attr:`verify` into what ``httpx`` expects.

        Returns:
            An SSL context backed by the operating system's certificate store
            for ``"system"``, otherwise the setting unchanged.
        """
        if self.verify == "system":
            import truststore

            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return self.verify
