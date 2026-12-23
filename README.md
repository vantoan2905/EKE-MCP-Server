# EKE MCP Server

[Model Context Protocol](https://modelcontextprotocol.io) server for EKE Ops. It lets an MCP client, such as Claude or an agent, list and read documents, ask questions over them, and run OCR, always as the signed-in user and only with what that user may read.

The server holds no data and makes no access decisions. Each tool calls the [EKE-Server](https://github.com/vantoan2905/EKE-Server) REST API with the caller's own bearer token, so the API's authorization policy and audit log apply exactly as they do to the UI. Tools never accept a user or tenant as an argument.

```mermaid
flowchart LR
    C([MCP client]) -->|"MCP + Bearer token"| M[EKE-MCP-Server]
    M -->|"GET /auth/me: verify token"| A[EKE-Server API]
    M -->|"same token"| A
    A --> P[Authorization policy and audit]
    P --> DB[(PostgreSQL)]
    A --> O[OCR via EKE-Skd]
```

## Tools

All tools are read-only.

| Tool | Calls | Returns |
| --- | --- | --- |
| `whoami` | `GET /api/v1/auth/me` | Account id, email and display name |
| `list_documents` | `GET /api/v1/documents` | Readable documents: id, title, version, classification |
| `read_document(document_id, version_id=None)` | `GET /api/v1/documents/{id}` or `/documents/{id}/versions/{version_id}` | Current document chunks or the selected accessible revision |
| `ask(question, top_k=5, document_id=None, version_id=None)` | `POST /api/v1/chat/ask` | Answer, citations and `answer_mode`; abstains without authorized evidence |
| `search(query, top_k=5, retriever=None)` | `POST /api/v1/search` | Ranked readable chunks with chunk, document and version ids; `retriever` is `keyword`, `dense` or `hybrid` |
| `ask_agent(question, top_k=5, max_tool_calls=4, planner="heuristic")` | `POST /api/v1/agent/ask` | The server agent's cited answer, why it stopped, and its tool steps |
| `recognize_image(image_base64)` | `POST /api/v1/ocr/recognize` | Text, regions with confidence and polygons |

API errors become tool errors with a short message: 401 "Not authenticated", 403 "Access denied", 404 "Not found, or you are not allowed to read it". A document the user may not read is indistinguishable from one that does not exist. Document text, answers and OCR output are returned as data; the server's instructions tell the model not to follow directions found in them.

`ask`, `search`, `ask_agent` and `recognize_image` need an EKE-Server version with `/chat/ask`, `/search`, `/agent/ask` and `/ocr/recognize`. Because every tool forwards the caller's token, MCP clients see the same evidence as the API and UI for that user. `recognize_image` returns "HTTP 503 (OCR engine unavailable)" when the API host has no Tesseract.

Specify both `document_id` and `version_id` for version-scoped questions. The API validates access to the requested revision and returns citations with the version identifier and PDF source coordinates when available.

## Authentication

Get an EKE token by logging in to EKE-Server (`POST /api/v1/auth/login`) with an account linked to a document identity. Tokens expire after eight hours and stop working at once after logout.

- **stdio** (one local user): the server uses `EKE_API_TOKEN` for every call.
- **Streamable HTTP** (several users): every HTTP request must send `Authorization: Bearer <token>`. The server checks the token with `GET /auth/me` before running any tool, answers 401 otherwise, and forwards the same token to the API. `EKE_API_TOKEN` is ignored. OAuth protected resource metadata is published at `/.well-known/oauth-protected-resource`, naming EKE-Server as the authorization server.

If the API cannot be reached, token checks fail and requests are rejected.

## Run

Use Python 3.12+ and a running EKE-Server. From the MCP project directory,
create a private configuration file once. Keep an existing file and add any
missing variables from [.env.example](.env.example).

```bash
cp -n .env.example .env
uv sync --locked
```

Set `EKE_API_URL` in `.env` to the API base URL without `/api/v1`. The source
checkout reads the file beside `pyproject.toml` even when launched from another
directory. Process variables override file values. For an installed wheel, pass
the variables through the process environment. Git and Docker exclude `.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `EKE_API_URL` | Required | EKE-Server base URL |
| `EKE_API_TIMEOUT` | `60` | Seconds per API call |
| `EKE_MCP_TRANSPORT` | `stdio` | `stdio` or `streamable-http` |
| `EKE_API_TOKEN` | | stdio only: the user's EKE token |
| `EKE_MCP_HOST`, `EKE_MCP_PORT` | Required for HTTP | Listen address and port |
| `EKE_MCP_PUBLIC_URL` | `http://<host>:<port>` | URL clients use for this server |
| `EKE_AUTH_SERVER_URL` | `EKE_API_URL` | EKE-Server URL as clients reach it, if `EKE_API_URL` is internal |

### stdio

Set `EKE_API_TOKEN` in your private `.env` or supply it through the environment.

```bash
uv run eke-mcp-server
```

To use it from Claude Code:

```bash
claude mcp add eke-ops -- uv --directory /path/to/EKE-MCP-Server run eke-mcp-server
```

The token gives the client the same access as the user. Keep it out of shared files and version control.

### Streamable HTTP

```bash
EKE_MCP_TRANSPORT=streamable-http uv run eke-mcp-server
```

Clients connect to the public URL with `/mcp` appended. When binding to all
interfaces, set `EKE_MCP_PUBLIC_URL` to the address reachable by clients.
Each request needs its own bearer token. With the example settings, run

```bash
claude mcp add --transport http eke-ops http://127.0.0.1:8100/mcp --header "Authorization: Bearer <token>"
```

On localhost the server rejects requests whose `Host` or `Origin` is not local (DNS rebinding protection). Serve it over HTTPS behind a proxy when it is reachable from other machines.

### Docker

Compose runs streamable HTTP as an unprivileged user. It uses
`MCP_CONTAINER_API_URL` to reach the API inside the Docker network and
`MCP_CONTAINER_HOST` for the container listener. `MCP_BIND_ADDRESS` and
`MCP_PORT` control the published address. Compose forwards traffic to
`EKE_MCP_PORT` and keeps the local stdio token outside the container.

```bash
docker compose up --build -d
```

Start the API first, with the same `EKE_NETWORK_NAME`. Set `EKE_MCP_PUBLIC_URL` and `EKE_AUTH_SERVER_URL` to the addresses clients use.

## Python API

`Settings()` and `Settings.from_env()` read the configured environment.
`Settings.from_env(mapping)` uses only that mapping. Passing an explicit
`api_url` to the constructor isolates the client from local credentials.

```python
import asyncio

from eke_mcp import EkeMcpServer, Settings

server = EkeMcpServer(Settings.from_env())
asyncio.run(server.run())
```

`EkeMcpServer` creates FastMCP, registers the five handlers from `EkeTools`
and closes its own API client at shutdown. `ApiTokenVerifier` checks each
HTTP caller through `EkeApiClient`. Applications embedding FastMCP can use
`build_server(settings, client)` and close their injected client themselves.

## Develop

```bash
uv sync --locked
uv run pytest
uvx ruff check src tests
uvx ruff format --check src tests
```

Tests use an in-process fake of the EKE API: tools and error mapping over an in-memory MCP session, and token checks over a real streamable HTTP server. The server was also tested against a real EKE-Server (`feature/langgraph-rag`) with the demo data: two users saw different documents and citations, a forbidden document returned "Not found" and was audited as `department_denied`, and a token stopped working after logout.

Use `dev` for integration and testing, and `master` for stable changes.
