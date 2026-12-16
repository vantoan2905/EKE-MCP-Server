"""Command-line entry point for eke-mcp-server and python -m eke_mcp."""

import asyncio
import sys

from .server import EkeMcpServer
from .settings import Settings


def main() -> int:
    """Validate configuration before starting the selected MCP transport."""
    try:
        settings = Settings.from_env()
        if not settings.is_http and not settings.api_token:
            raise ValueError(
                "set EKE_API_TOKEN for stdio, or use EKE_MCP_TRANSPORT=streamable-http"
            )
        server = EkeMcpServer(settings)
    except ValueError as exc:
        print(f"eke-mcp-server: {exc}", file=sys.stderr)
        return 2

    asyncio.run(server.run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
