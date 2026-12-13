"""Async client for the EKE-Server REST API. Every call carries the caller's own token."""
from typing import Any
from urllib.parse import quote

import httpx

from .api_error import ApiError


class EkeApiClient:
    """Calls ``/api/v1`` on EKE-Server.

    The token is passed per call and never stored, so one client can serve many
    users. Authorization and audit happen in the API; this client only forwards.
    """

    def __init__(self, base_url: str, *, timeout: float = 60.0, transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(base_url=f"{base_url.rstrip('/')}/api/v1", timeout=timeout,
                                       transport=transport, follow_redirects=False)

    async def me(self, token: str) -> dict[str, Any]:
        return await self._request("GET", "/auth/me", token)

    async def list_documents(self, token: str) -> list[dict[str, Any]]:
        return await self._request("GET", "/documents", token)

    async def read_document(self, token: str, document_id: str) -> dict[str, Any]:
        if not document_id or document_id in (".", "..") or len(document_id) > 256:
            raise ApiError(404, "invalid document id")
        return await self._request("GET", f"/documents/{quote(document_id, safe='')}", token)

    async def ask(self, token: str, question: str, top_k: int) -> dict[str, Any]:
        return await self._request("POST", "/chat/ask", token, json={"question": question, "top_k": top_k})

    async def recognize_image(self, token: str, image: bytes) -> dict[str, Any]:
        files = {"file": ("image", image, "application/octet-stream")}
        return await self._request("POST", "/ocr/recognize", token, files=files)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, token: str, **kwargs: Any) -> Any:
        if not token:
            raise ApiError(401, "no token")
        try:
            response = await self._http.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError(0, type(exc).__name__) from exc
        if response.is_success:
            return response.json()
        detail = None
        try:
            body = response.json()
            if isinstance(body, dict) and isinstance(body.get("detail"), str):
                detail = body["detail"]
        except ValueError:
            pass
        raise ApiError(response.status_code, detail)
