"""Check server ownership and token isolation across transports."""

from unittest.mock import AsyncMock

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from eke_mcp import ApiTokenVerifier, EkeApiClient, EkeMcpServer, Settings


async def test_stdio_closes_its_client_when_transport_stops(monkeypatch):
    server = EkeMcpServer(Settings(api_url="https://api.test", api_token="fixture"))
    close = AsyncMock(wraps=server._client.aclose)
    monkeypatch.setattr(server._client, "aclose", close)
    monkeypatch.setattr(server.mcp, "run_stdio_async", AsyncMock(side_effect=RuntimeError("stop")))
    with pytest.raises(RuntimeError, match="stop"):
        await server.run()
    close.assert_awaited_once()


async def test_http_ignores_stdio_token_and_leaves_injected_client_open(monkeypatch):
    settings = Settings(
        api_url="https://api.test",
        transport="streamable-http",
        host="mcp.test",
        port=9090,
        api_token="stdio-only",
    )
    client = AsyncMock(spec=EkeApiClient)
    server = EkeMcpServer(settings, client)
    run = AsyncMock()
    monkeypatch.setattr(server.mcp, "run_streamable_http_async", run)
    with pytest.raises(ToolError, match="Not authenticated"):
        await server.tools.whoami()
    client.me.assert_not_awaited()
    await server.run()
    run.assert_awaited_once()
    client.aclose.assert_not_awaited()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="malformed"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"id": ""}),
        httpx.Response(503, text="temporarily offline"),
    ],
)
async def test_token_check_rejects_unusable_api_responses(response):
    client = EkeApiClient(
        "https://api.test", transport=httpx.MockTransport(lambda request: response)
    )
    try:
        assert await ApiTokenVerifier(client).verify_token("token") is None
    finally:
        await client.aclose()
