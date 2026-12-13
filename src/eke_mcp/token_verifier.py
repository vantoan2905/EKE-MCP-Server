"""Verify MCP bearer tokens by asking the EKE API who they belong to."""
import logging

from mcp.server.auth.provider import AccessToken

from .api_client import EkeApiClient
from .api_error import ApiError

logger = logging.getLogger(__name__)


class ApiTokenVerifier:
    """A token is valid when EKE-Server accepts it at ``GET /auth/me``.

    EKE-Server issues and revokes tokens, so this server keeps no secret and
    sees revocation and expiry at once.
    """

    def __init__(self, client: EkeApiClient):
        self._client = client

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            account = await self._client.me(token)
        except ApiError as exc:
            if exc.status not in (401, 403):
                # Fail closed: an unreachable or failing API cannot vouch for the token.
                logger.warning("Token check failed: %s", exc.message)
            return None
        account_id = str(account.get("id", ""))
        return AccessToken(token=token, client_id=account_id or "eke", scopes=[], subject=account_id or None)
