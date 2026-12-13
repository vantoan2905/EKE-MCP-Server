"""Error returned by the EKE API, with a message safe to show to an MCP client."""

_MESSAGES = {
    401: "Not authenticated: the EKE token is missing, invalid or expired.",
    403: "Access denied by the EKE API.",
    404: "Not found, or you are not allowed to read it.",
}


class ApiError(Exception):
    def __init__(self, status: int, detail: str | None = None):
        self.status = status
        self.detail = detail
        super().__init__(self.message)

    @property
    def message(self) -> str:
        if self.status == 0:
            return f"The EKE API is unreachable: {self.detail}"
        base = _MESSAGES.get(self.status, f"The EKE API returned HTTP {self.status}.")
        return f"{base} ({self.detail})" if self.detail else base
