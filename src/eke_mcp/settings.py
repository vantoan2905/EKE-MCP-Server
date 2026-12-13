"""Server configuration read from environment variables."""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Transport = Literal["stdio", "streamable-http"]


@dataclass(frozen=True)
class Settings:
    """Where the EKE API is, and how this server talks to MCP clients.

    With ``stdio`` the server acts for one user, whose token is ``api_token``.
    With ``streamable-http`` every request must carry its own bearer token, and
    ``api_token`` is ignored.
    """

    api_url: str = "http://127.0.0.1:8000"
    api_timeout: float = 60.0
    transport: Transport = "stdio"
    api_token: str | None = None
    host: str = "127.0.0.1"
    port: int = 8100
    public_url: str | None = None
    auth_server_url: str | None = None

    def __post_init__(self) -> None:
        if self.transport not in ("stdio", "streamable-http"):
            raise ValueError("EKE_MCP_TRANSPORT must be stdio or streamable-http")
        if not self.api_url.startswith(("http://", "https://")):
            raise ValueError("EKE_API_URL must be an http or https URL")
        if self.api_timeout <= 0:
            raise ValueError("EKE_API_TIMEOUT must be positive")
        object.__setattr__(self, "api_url", self.api_url.rstrip("/"))

    @property
    def resource_url(self) -> str:
        """URL clients use to reach this server over HTTP."""
        host = "127.0.0.1" if self.host in ("0.0.0.0", "::", "") else self.host
        return (self.public_url or f"http://{host}:{self.port}").rstrip("/")

    @property
    def authorization_server_url(self) -> str:
        """Where clients get tokens (EKE-Server login), as clients reach it; may differ from api_url."""
        return (self.auth_server_url or self.api_url).rstrip("/")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            api_url=env.get("EKE_API_URL", cls.api_url),
            api_timeout=float(env.get("EKE_API_TIMEOUT", cls.api_timeout)),
            transport=env.get("EKE_MCP_TRANSPORT", cls.transport),  # type: ignore[arg-type]
            api_token=env.get("EKE_API_TOKEN") or None,
            host=env.get("EKE_MCP_HOST", cls.host),
            port=int(env.get("EKE_MCP_PORT", cls.port)),
            public_url=env.get("EKE_MCP_PUBLIC_URL") or None,
            auth_server_url=env.get("EKE_AUTH_SERVER_URL") or None,
        )
