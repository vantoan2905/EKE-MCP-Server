"""In-process stand-in for the EKE-Server API, with the same status codes and shapes."""

import json
from typing import Any

import httpx

ACCOUNTS = {
    "tok-eng": {
        "id": "acc-eng",
        "email": "eng@example.com",
        "display_name": "Eng",
        "user": "user-eng",
    },
    "tok-fin": {
        "id": "acc-fin",
        "email": "fin@example.com",
        "display_name": "Fin",
        "user": "user-fin",
    },
    "tok-unlinked": {
        "id": "acc-new",
        "email": "new@example.com",
        "display_name": "New",
        "user": None,
    },
}
DOCUMENTS = {
    "doc-eng": {
        "id": "doc-eng",
        "title": "Atlas design",
        "version": 1,
        "classification": "internal",
        "readers": {"user-eng"},
        "chunks": [{"id": "chunk-eng-1", "text": "Atlas uses PostgreSQL."}],
    },
    "doc-fin": {
        "id": "doc-fin",
        "title": "Atlas budget",
        "version": 2,
        "classification": "confidential",
        "readers": {"user-fin"},
        "chunks": [{"id": "chunk-fin-1", "text": "Atlas costs 10k."}],
    },
}


class FakeApi:
    """Serve deterministic responses and retain requests for transport assertions."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.raw_path.decode().partition("?")[0]
        if not path.startswith("/api/v1/"):
            return self._error(404, "Not Found")
        path = path.removeprefix("/api/v1")
        auth = request.headers.get("authorization", "")
        account = ACCOUNTS.get(auth.removeprefix("Bearer ")) if auth.startswith("Bearer ") else None
        if account is None:
            return self._error(401, "invalid or expired token")
        if path == "/auth/me":
            return httpx.Response(
                200, json={key: account[key] for key in ("id", "email", "display_name")}
            )
        user = account["user"]
        if user is None:
            return self._error(403, "account has no document identity")

        readable = [doc for doc in DOCUMENTS.values() if user in doc["readers"]]
        if request.method == "GET" and path == "/documents":
            return httpx.Response(200, json=[self._summary(doc) for doc in readable])
        if request.method == "GET" and path.startswith("/documents/"):
            return self._read_document(path.removeprefix("/documents/"), readable)
        if request.method == "POST" and path == "/chat/ask":
            return self._ask(json.loads(request.content), readable)
        if request.method == "POST" and path == "/search":
            return self._search(json.loads(request.content), readable)
        if request.method == "POST" and path == "/agent/ask":
            body = json.loads(request.content)
            answer = json.loads(self._ask(body, readable).content)
            return httpx.Response(
                200,
                json={
                    **answer,
                    "answer_mode": "agent:heuristic-2",
                    "terminated": "answered" if answer["citations"] else "abstained",
                    "steps": [{"action": "search", "query": body["question"], "refs": []}],
                },
            )
        if request.method == "POST" and path == "/ocr/recognize":
            return self._recognize(request.content)
        return self._error(404, "Not Found")

    def _read_document(self, document_id: str, readable: list[dict[str, Any]]) -> httpx.Response:
        for document in readable:
            if document["id"] == document_id:
                return httpx.Response(
                    200, json={**self._summary(document), "chunks": document["chunks"]}
                )
        return self._error(404, "document not found")

    @staticmethod
    def _ask(body: dict[str, Any], readable: list[dict[str, Any]]) -> httpx.Response:
        words = body["question"].lower().split()
        hits = [
            (doc, chunk)
            for doc in readable
            for chunk in doc["chunks"]
            if any(word in chunk["text"].lower() for word in words)
        ][: body["top_k"]]
        if not hits:
            return httpx.Response(
                200,
                json={
                    "answer": "No authorized evidence.",
                    "citations": [],
                    "answer_mode": "abstain",
                },
            )
        citations = [
            {
                "chunk_id": chunk["id"],
                "document_id": doc["id"],
                "title": doc["title"],
                "version": doc["version"],
                "score": 1.0,
            }
            for doc, chunk in hits
        ]
        answer = " ".join(f"[{chunk['id']}] {chunk['text']}" for _, chunk in hits)
        return httpx.Response(
            200, json={"answer": answer, "citations": citations, "answer_mode": "extractive"}
        )

    @staticmethod
    def _search(body: dict[str, Any], readable: list[dict[str, Any]]) -> httpx.Response:
        words = body["query"].lower().split()
        hits = [
            {
                "chunk_id": chunk["id"],
                "document_id": doc["id"],
                "version_id": None,
                "title": doc["title"],
                "version": doc["version"],
                "text": chunk["text"],
                "score": 1.0,
                "source_locations": [],
                "metadata": {"retriever": "keyword-ts-1"},
            }
            for doc in readable
            for chunk in doc["chunks"]
            if any(word in chunk["text"].lower() for word in words)
        ][: body["top_k"]]
        return httpx.Response(
            200, json={"retriever": body.get("retriever") or "keyword", "hits": hits}
        )

    def _recognize(self, content: bytes) -> httpx.Response:
        if b"\x89PNG" not in content:
            return self._error(415, "unsupported image format")
        region = {"text": "Hello", "confidence": 0.9, "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]}
        return httpx.Response(
            200,
            json={"provider": "tesseract", "text": "Hello", "metadata": {}, "regions": [region]},
        )

    @staticmethod
    def _summary(document: dict[str, Any]) -> dict[str, Any]:
        return {key: document[key] for key in ("id", "title", "version", "classification")}

    @staticmethod
    def _error(status: int, detail: str) -> httpx.Response:
        return httpx.Response(status, json={"detail": detail})
