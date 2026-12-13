"""Run the server: ``eke-mcp-server`` or ``python -m eke_mcp``. Configuration comes from the environment."""
import sys

from .server import build_server
from .settings import Settings


def main() -> int:
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        print(f"eke-mcp-server: {exc}", file=sys.stderr)
        return 2
    if settings.transport == "stdio" and not settings.api_token:
        print("eke-mcp-server: set EKE_API_TOKEN for stdio, or use EKE_MCP_TRANSPORT=streamable-http",
              file=sys.stderr)
        return 2
    build_server(settings).run(transport=settings.transport)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
