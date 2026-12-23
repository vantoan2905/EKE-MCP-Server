import base64
import json
from contextlib import asynccontextmanager

import httpx
from fake_api import FakeApi
from mcp.shared.memory import create_connected_server_and_client_session

from eke_mcp import EkeApiClient, Settings, build_server
from eke_mcp import server as server_module

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@asynccontextmanager
async def session(token="tok-eng", api=None, api_transport=None):
    api = api or FakeApi()
    client = EkeApiClient("http://api.test", transport=api_transport or api.transport())
    server = build_server(Settings(api_url="http://api.test", api_token=token), client)
    try:
        async with create_connected_server_and_client_session(server) as s:
            await s.initialize()
            yield s, api
    finally:
        await client.aclose()


def data(result):
    assert not result.isError, result.content[0].text
    value = result.structuredContent
    return value["result"] if set(value) == {"result"} else value


def error(result):
    assert result.isError
    return result.content[0].text.split(": ", 1)[1]  # drop "Error executing tool <name>: "


async def test_tools_are_listed_read_only_with_schemas():
    async with session() as (s, _):
        tools = {t.name: t for t in (await s.list_tools()).tools}
    assert set(tools) == {
        "whoami",
        "list_documents",
        "read_document",
        "ask",
        "search",
        "ask_agent",
        "recognize_image",
    }
    assert all(t.annotations.readOnlyHint for t in tools.values())
    assert tools["ask"].inputSchema["properties"]["top_k"]["maximum"] == 20
    assert "user_id" not in json.dumps([t.inputSchema for t in tools.values()])


async def test_tools_return_only_what_the_user_may_read():
    async with session() as (s, api):
        assert data(await s.call_tool("whoami", {}))["id"] == "acc-eng"
        assert [d["id"] for d in data(await s.call_tool("list_documents", {}))] == ["doc-eng"]
        document = data(await s.call_tool("read_document", {"document_id": "doc-eng"}))
        assert document["chunks"][0]["id"] == "chunk-eng-1"
        answer = data(await s.call_tool("ask", {"question": "Atlas", "top_k": 3}))
        assert [c["chunk_id"] for c in answer["citations"]] == ["chunk-eng-1"]
        assert "10k" not in answer["answer"]
    assert {r.headers["authorization"] for r in api.requests} == {"Bearer tok-eng"}


async def test_search_and_agent_tools_act_as_the_caller():
    async with session() as (s, api):
        found = data(await s.call_tool("search", {"query": "Atlas", "retriever": "hybrid"}))
        assert found["retriever"] == "hybrid"
        assert [hit["chunk_id"] for hit in found["hits"]] == ["chunk-eng-1"]
        answer = data(await s.call_tool("ask_agent", {"question": "Atlas", "max_tool_calls": 2}))
        assert [c["chunk_id"] for c in answer["citations"]] == ["chunk-eng-1"]
        assert answer["terminated"] == "answered"
        assert "10k" not in json.dumps(answer)
    bodies = [json.loads(r.content) for r in api.requests if r.method == "POST"]
    assert bodies[0] == {"query": "Atlas", "top_k": 5, "retriever": "hybrid"}
    assert bodies[1] == {
        "question": "Atlas",
        "top_k": 5,
        "max_tool_calls": 2,
        "planner": "heuristic",
    }
    async with session(token="tok-fin") as (s, _):
        found = data(await s.call_tool("search", {"query": "Atlas"}))
        assert [hit["chunk_id"] for hit in found["hits"]] == ["chunk-fin-1"]


async def test_api_client_survives_the_end_of_a_session(monkeypatch):
    # Over streamable HTTP each MCP session runs the server lifespan; the server's own API client
    # must stay open for the next session.
    api = FakeApi()
    monkeypatch.setattr(
        server_module,
        "EkeApiClient",
        lambda url, timeout: EkeApiClient(url, timeout=timeout, transport=api.transport()),
    )
    server = build_server(Settings(api_url="http://api.test", api_token="tok-eng"))
    for _ in range(2):
        async with create_connected_server_and_client_session(server) as s:
            await s.initialize()
            assert data(await s.call_tool("whoami", {}))["id"] == "acc-eng"


async def test_denied_and_missing_documents_look_the_same():
    async with session() as (s, _):
        assert error(await s.call_tool("read_document", {"document_id": "doc-fin"})).startswith(
            "Not found"
        )
        assert error(await s.call_tool("read_document", {"document_id": "nope"})).startswith(
            "Not found"
        )


async def test_document_id_cannot_reach_other_endpoints():
    async with session() as (s, api):
        error(await s.call_tool("read_document", {"document_id": "../chat/ask"}))
        error(await s.call_tool("read_document", {"document_id": ".."}))
    paths = [r.url.raw_path.decode() for r in api.requests]
    assert paths == ["/api/v1/documents/..%2Fchat%2Fask"]


async def test_api_errors_become_tool_errors():
    async with session(token="tok-unlinked") as (s, _):
        assert error(await s.call_tool("list_documents", {})).startswith("Access denied")
    async with session(token="tok-bad") as (s, _):
        assert error(await s.call_tool("whoami", {})).startswith("Not authenticated")

    def down(request):
        raise httpx.ConnectError("refused")

    async with session(api_transport=httpx.MockTransport(down)) as (s, _):
        assert "unreachable" in error(await s.call_tool("whoami", {}))


async def test_ask_validates_input_before_calling_the_api():
    async with session() as (s, api):
        error(await s.call_tool("ask", {"question": "Atlas", "top_k": 50}))
        error(await s.call_tool("ask", {"question": ""}))
    assert api.requests == []


async def test_recognize_image_uploads_decoded_bytes():
    async with session() as (s, api):
        result = data(
            await s.call_tool("recognize_image", {"image_base64": base64.b64encode(PNG).decode()})
        )
        assert result["text"] == "Hello"
        assert PNG in api.requests[-1].content
        assert error(
            await s.call_tool("recognize_image", {"image_base64": "not base64!"})
        ).startswith("image_base64")
        assert "unsupported image format" in error(
            await s.call_tool(
                "recognize_image", {"image_base64": base64.b64encode(b"GIF89a").decode()}
            )
        )
