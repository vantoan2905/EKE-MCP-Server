"""Configuration for one EKE MCP server."""

import os
from collections.abc import Mapping
from ipaddress import ip_address
from math import isfinite
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from dotenv import dotenv_values

Transport = Literal["stdio", "streamable-http"]
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings:
    """Read local settings or configure an isolated API connection explicitly."""

    def __init__(
        self,
        api_url: str | None = None,
        api_timeout: float | None = None,
        transport: Transport | None = None,
        api_token: str | None = None,
        host: str | None = None,
        port: int | None = None,
        public_url: str | None = None,
        auth_server_url: str | None = None,
        *,
        env: Mapping[str, str] | None = None,
    ) -> None:
        # An explicitly supplied API endpoint must not inherit a local user's token.
        if env is None:
            env = self._read_environment() if api_url is None else {}

        self.api_url = self._url(
            "EKE_API_URL", api_url if api_url is not None else env.get("EKE_API_URL")
        )
        self.api_timeout = self._timeout(
            api_timeout if api_timeout is not None else env.get("EKE_API_TIMEOUT", "60")
        )
        self.transport = self._transport(transport or env.get("EKE_MCP_TRANSPORT", "stdio"))
        self.api_token = api_token if api_token is not None else env.get("EKE_API_TOKEN") or None
        self.host = (host if host is not None else env.get("EKE_MCP_HOST", "")).strip()
        self.port = self._port(port if port is not None else env.get("EKE_MCP_PORT"))
        self.public_url = public_url or env.get("EKE_MCP_PUBLIC_URL") or None
        self.auth_server_url = auth_server_url or env.get("EKE_AUTH_SERVER_URL") or None

        if self.public_url:
            self.public_url = self._url("EKE_MCP_PUBLIC_URL", self.public_url)
        if self.auth_server_url:
            self.auth_server_url = self._url("EKE_AUTH_SERVER_URL", self.auth_server_url)
        if self.is_http:
            if not self.host or self.port is None:
                raise ValueError("EKE_MCP_HOST and EKE_MCP_PORT are required for streamable-http")
            self.public_url = self.public_url or self._listen_url()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Self:
        """Use the supplied mapping alone, or read the project file and process environment."""
        return cls(env=env)

    @staticmethod
    def _read_environment() -> dict[str, str]:
        values = {key: value for key, value in dotenv_values(ENV_FILE).items() if value is not None}
        return {**values, **os.environ}

    @staticmethod
    def _url(name: str, raw: str | None) -> str:
        value = (raw or "").strip().rstrip("/")
        try:
            parsed = urlsplit(value)
            if parsed.scheme in {"http", "https"} and parsed.hostname and parsed.port != 0:
                return value
        except ValueError:
            pass
        raise ValueError(f"{name} must be an HTTP or HTTPS URL with a valid host and port")

    @staticmethod
    def _timeout(raw: str | float) -> float:
        try:
            timeout = float(raw)
        except ValueError as exc:
            raise ValueError("EKE_API_TIMEOUT must be a number") from exc
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("EKE_API_TIMEOUT must be positive and finite")
        return timeout

    @staticmethod
    def _transport(value: str) -> Transport:
        if value == "stdio" or value == "streamable-http":
            return value
        raise ValueError("EKE_MCP_TRANSPORT must be stdio or streamable-http")

    @staticmethod
    def _port(raw: str | int | None) -> int | None:
        if raw is None:
            return None
        try:
            port = int(raw)
        except ValueError as exc:
            raise ValueError("EKE_MCP_PORT must be an integer") from exc
        if not 1 <= port <= 65535:
            raise ValueError("EKE_MCP_PORT must be between 1 and 65535")
        return port

    def _listen_url(self) -> str:
        if not self.host or self.port is None:
            raise ValueError("Set EKE_MCP_PUBLIC_URL or both EKE_MCP_HOST and EKE_MCP_PORT")
        try:
            address = ip_address(self.host)
        except ValueError:
            host = self.host
        else:
            if address.is_unspecified:
                raise ValueError("Set EKE_MCP_PUBLIC_URL when listening on all interfaces")
            host = f"[{address}]" if address.version == 6 else str(address)
        return f"http://{host}:{self.port}"

    @property
    def is_http(self) -> bool:
        return self.transport == "streamable-http"

    @property
    def resource_url(self) -> str:
        """URL clients use to reach this server over HTTP."""
        return self.public_url or self._listen_url()

    @property
    def authorization_server_url(self) -> str:
        """EKE-Server URL reachable by the MCP client."""
        return self.auth_server_url or self.api_url
