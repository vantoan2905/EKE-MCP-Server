"""Verify each HTTP bearer token against EKE-Server."""

import logging

from mcp.server.auth.provider import AccessToken

from .api_client import EkeApiClient
from .api_error import ApiError

logger = logging.getLogger(__name__)


class ApiTokenVerifier:
    """Ask the API for the current identity on every request, including after logout."""

    def __init__(self, client: EkeApiClient) -> None:
        self._client = client

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            account = await self._client.me(token)
        except ApiError as exc:
            if exc.status not in (401, 403):
                logger.warning("Token check failed with API status %d", exc.status)
            return None

        account_id = account.get("id")
        if not isinstance(account_id, str) or not account_id.strip():
            logger.warning("Token check returned no valid account id")
            return None
        return AccessToken(token=token, client_id=account_id, scopes=[], subject=account_id)
