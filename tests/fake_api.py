"""In-process stand-in for the EKE-Server API, with the same status codes and shapes."""
import json

import httpx

ACCOUNTS = {
    "tok-eng": {"id": "acc-eng", "email": "eng@example.com", "display_name": "Eng", "user": "user-eng"},
    "tok-fin": {"id": "acc-fin", "email": "fin@example.com", "display_name": "Fin", "user": "user-fin"},
    "tok-unlinked": {"id": "acc-new", "email": "new@example.com", "display_name": "New", "user": None},
}
DOCUMENTS = {
    "doc-eng": {"id": "doc-eng", "title": "Atlas design", "version": 1, "classification": "internal",
                "readers": {"user-eng"}, "chunks": [{"id": "chunk-eng-1", "text": "Atlas uses PostgreSQL."}]},
    "doc-fin": {"id": "doc-fin", "title": "Atlas budget", "version": 2, "classification": "confidential",
                "readers": {"user-fin"}, "chunks": [{"id": "chunk-fin-1", "text": "Atlas costs 10k."}]},
}


class FakeApi:
    def __init__(self):
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.raw_path.decode().split("?")[0]
        if not path.startswith("/api/v1/"):
            return _error(404, "Not Found")
        path = path.removeprefix("/api/v1")
        auth = request.headers.get("authorization", "")
        account = ACCOUNTS.get(auth.removeprefix("Bearer ")) if auth.startswith("Bearer ") else None
        if account is None:
            return _error(401, "invalid or expired token")
        if path == "/auth/me":
            return httpx.Response(200, json={k: account[k] for k in ("id", "email", "display_name")})
        user = account["user"]
        if user is None:
            return _error(403, "account has no document identity")
        readable = [d for d in DOCUMENTS.values() if user in d["readers"]]
        if path == "/documents" and request.method == "GET":
            return httpx.Response(200, json=[_summary(d) for d in readable])
        if path.startswith("/documents/") and request.method == "GET":
            document = DOCUMENTS.get(path.removeprefix("/documents/"))
            if document is None or user not in document["readers"]:
                return _error(404, "document not found")
            return httpx.Response(200, json={**_summary(document), "chunks": document["chunks"]})
        if path == "/chat/ask" and request.method == "POST":
            body = json.loads(request.content)
            hits = [(d, c) for d in readable for c in d["chunks"]
                    if any(w.lower() in c["text"].lower() for w in body["question"].split())][: body["top_k"]]
            if not hits:
                return httpx.Response(200, json={"answer": "No authorized evidence.", "citations": [],
                                                 "answer_mode": "abstain"})
            return httpx.Response(200, json={
                "answer": " ".join(f"[{c['id']}] {c['text']}" for _, c in hits),
                "citations": [{"chunk_id": c["id"], "document_id": d["id"], "title": d["title"],
                               "version": d["version"], "score": 1.0} for d, c in hits],
                "answer_mode": "extractive"})
        if path == "/ocr/recognize" and request.method == "POST":
            content = request.content
            if b"\x89PNG" not in content:
                return _error(415, "unsupported image format")
            return httpx.Response(200, json={"provider": "tesseract", "text": "Hello", "metadata": {},
                                             "regions": [{"text": "Hello", "confidence": 0.9,
                                                          "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]}]})
        return _error(404, "Not Found")


def _summary(document):
    return {k: document[k] for k in ("id", "title", "version", "classification")}


def _error(status, detail):
    return httpx.Response(status, json={"detail": detail})
