"""Async EKE-Server client with request-scoped bearer tokens."""

from typing import Any
from urllib.parse import quote

import httpx

from .api_error import ApiError

type JsonObject = dict[str, Any]


class EkeApiClient:
    """Share the HTTP connection pool while keeping caller credentials separate."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/api/v1",
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
        )

    async def me(self, token: str) -> JsonObject:
        return await self._request("GET", "/auth/me", token)

    async def list_documents(self, token: str) -> list[JsonObject]:
        documents = await self._request("GET", "/documents", token, response_type=list)
        if not all(isinstance(document, dict) for document in documents):
            raise ApiError(502, "Invalid document list")
        return documents

    async def read_document(
        self, token: str, document_id: str, version_id: str | None = None
    ) -> JsonObject:
        if not document_id or document_id in (".", "..") or len(document_id) > 256:
            raise ApiError(404, "invalid document id")
        path = f"/documents/{quote(document_id, safe='')}"
        if version_id is not None:
            if not version_id or version_id in (".", "..") or len(version_id) > 256:
                raise ApiError(404, "invalid version id")
            path += f"/versions/{quote(version_id, safe='')}"
        return await self._request("GET", path, token)

    async def ask(
        self,
        token: str,
        question: str,
        top_k: int,
        document_id: str | None = None,
        version_id: str | None = None,
    ) -> JsonObject:
        body = {"question": question, "top_k": top_k}
        if document_id is not None or version_id is not None:
            body.update({"document_id": document_id, "version_id": version_id})
        return await self._request("POST", "/chat/ask", token, json=body)

    async def search(
        self, token: str, query: str, top_k: int, retriever: str | None = None
    ) -> JsonObject:
        body: JsonObject = {"query": query, "top_k": top_k}
        if retriever is not None:
            body["retriever"] = retriever
        return await self._request("POST", "/search", token, json=body)

    async def ask_agent(
        self, token: str, question: str, top_k: int, max_tool_calls: int, planner: str
    ) -> JsonObject:
        body = {
            "question": question,
            "top_k": top_k,
            "max_tool_calls": max_tool_calls,
            "planner": planner,
        }
        return await self._request("POST", "/agent/ask", token, json=body)

    async def recognize_image(self, token: str, image: bytes) -> JsonObject:
        files = {"file": ("image", image, "application/octet-stream")}
        return await self._request("POST", "/ocr/recognize", token, files=files)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        token: str,
        *,
        response_type: type = dict,
        **kwargs: Any,
    ) -> Any:
        if not token:
            raise ApiError(401, "no token")
        headers = {"Authorization": f"Bearer {token}"}
        try:
            response = await self._http.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError(0, type(exc).__name__) from exc
        return self._parse_response(response, response_type)

    @staticmethod
    def _parse_response(response: httpx.Response, response_type: type) -> Any:
        try:
            body = response.json()
        except ValueError as exc:
            if response.is_success:
                raise ApiError(502, "Invalid JSON from EKE-Server") from exc
            raise ApiError(response.status_code) from exc

        if not response.is_success:
            detail = body.get("detail") if isinstance(body, dict) else None
            raise ApiError(response.status_code, detail if isinstance(detail, str) else None)
        if not isinstance(body, response_type):
            raise ApiError(502, "Unexpected response from EKE-Server")
        return body
