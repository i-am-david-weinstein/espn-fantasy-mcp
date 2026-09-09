"""Public errors never include transport exceptions or ESPN response bodies."""


class ClientError(ValueError):
    """An application-authored message safe to return to an MCP caller."""


def safe_error(error: Exception) -> str:
    if isinstance(error, ClientError):
        return str(error)
    return "ESPN operation failed; transport details withheld to protect credentials"
