"""Streamable HTTP: every request must carry an EKE token, verified against the API."""

import asyncio
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fake_api import FakeApi
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from eke_mcp import EkeApiClient, Settings, build_server


@pytest.fixture
def server_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        settings = Settings(
            api_url="http://api.test",
            transport="streamable-http",
            host=host,
            port=port,
            api_token="tok-fin",
        )
        client = EkeApiClient(settings.api_url, transport=FakeApi().transport())
        app = build_server(settings, client).streamable_http_app()
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.05)
            yield settings.resource_url
        finally:
            server.should_exit = True
            thread.join(5)
            asyncio.run(client.aclose())


def test_requests_without_a_valid_token_are_rejected(server_url):
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "t", "version": "1"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}
    for auth in ({}, {"Authorization": "Bearer tok-bad"}):
        response = httpx.post(f"{server_url}/mcp", json=body, headers=headers | auth)
        assert response.status_code == 401
        assert "oauth-protected-resource" in response.headers["www-authenticate"]
    metadata = httpx.get(f"{server_url}/.well-known/oauth-protected-resource").json()
    assert metadata["authorization_servers"] == ["http://api.test/"]


@pytest.mark.parametrize(
    ("token", "account", "documents"),
    [
        ("tok-eng", "acc-eng", ["doc-eng"]),
        ("tok-fin", "acc-fin", ["doc-fin"]),
    ],
)
async def test_each_caller_acts_as_themselves(server_url, token, account, documents):
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
        async with streamable_http_client(f"{server_url}/mcp", http_client=http) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                me = await session.call_tool("whoami", {})
                listed = await session.call_tool("list_documents", {})
    assert me.structuredContent["id"] == account
    assert [d["id"] for d in listed.structuredContent["result"]] == documents
