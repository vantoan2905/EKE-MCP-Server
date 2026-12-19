"""Read-only MCP tools bound to one API client."""

import base64
import binascii
from collections.abc import Awaitable
from typing import Annotated, Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .api_client import EkeApiClient
from .api_error import ApiError
from .settings import Settings

MAX_IMAGE_BYTES = 25 * 1024 * 1024


class EkeTools:
    """Register tools and resolve the caller's identity for each invocation."""

    def __init__(self, client: EkeApiClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    def register(self, server: FastMCP) -> None:
        annotations = ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        )
        for handler in (
            self.whoami,
            self.list_documents,
            self.read_document,
            self.ask,
            self.recognize_image,
        ):
            server.add_tool(handler, annotations=annotations)

    def _token(self) -> str:
        if self._settings.is_http:
            access = get_access_token()
            if access is not None:
                return access.token
        elif self._settings.api_token:
            return self._settings.api_token
        raise ToolError(ApiError(401, "no token configured").message)

    @staticmethod
    async def _call[T](request: Awaitable[T]) -> T:
        try:
            return await request
        except ApiError as exc:
            raise ToolError(exc.message) from exc

    async def whoami(self) -> dict[str, Any]:
        """Return the EKE account these tools act for, including id, email and display name."""
        return await self._call(self._client.me(self._token()))

    async def list_documents(self) -> list[dict[str, Any]]:
        """List readable document ids, titles, versions and classifications without text."""
        return await self._call(self._client.list_documents(self._token()))

    async def read_document(
        self,
        document_id: Annotated[
            str, Field(description="Document id from list_documents or a citation")
        ],
        version_id: str | None = None,
    ) -> dict[str, Any]:
        """Read a document and its chunks. Inaccessible documents appear missing."""
        return await self._call(self._client.read_document(self._token(), document_id, version_id))

    async def ask(
        self,
        question: Annotated[
            str, Field(min_length=1, max_length=2000, description="Question in natural language")
        ],
        top_k: Annotated[
            int, Field(ge=1, le=20, description="Number of evidence chunks to retrieve")
        ] = 5,
        document_id: str | None = None,
        version_id: str | None = None,
    ) -> dict[str, Any]:
        """Return authorized excerpts with citations, or abstain when no evidence matches."""
        return await self._call(
            self._client.ask(self._token(), question, top_k, document_id, version_id)
        )

    async def recognize_image(
        self,
        image_base64: Annotated[
            str, Field(description="PNG, JPEG or WebP image, base64-encoded, up to 25 MB")
        ],
    ) -> dict[str, Any]:
        """Recognize image text and return regions, confidence scores and polygons."""
        image = self._decode_image(image_base64)
        return await self._call(self._client.recognize_image(self._token(), image))

    @staticmethod
    def _decode_image(encoded: str) -> bytes:
        if len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
            raise ToolError("Image exceeds 25 MB.")
        try:
            image = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ToolError("image_base64 is not valid base64.") from exc
        if not image:
            raise ToolError("Image is empty.")
        if len(image) > MAX_IMAGE_BYTES:
            raise ToolError("Image exceeds 25 MB.")
        return image
