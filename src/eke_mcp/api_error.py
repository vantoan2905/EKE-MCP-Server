"""Translate EKE-Server failures into MCP client messages."""


class ApiError(Exception):
    """Represent an HTTP failure or a connection error with status zero."""

    def __init__(self, status: int, detail: str | None = None) -> None:
        self.status = status
        self.detail = detail
        super().__init__(self.message)

    @property
    def message(self) -> str:
        match self.status:
            case 0:
                return f"The EKE API is unreachable: {self.detail}"
            case 401:
                return "Not authenticated: the EKE token is missing, invalid or expired."
            case 403:
                return "Access denied by the EKE API."
            case 404:
                return "Not found, or you are not allowed to read it."
            case _:
                message = f"The EKE API returned HTTP {self.status}."
                return f"{message} ({self.detail})" if self.detail else message
