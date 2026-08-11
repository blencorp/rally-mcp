"""Exception types for rally-mcp."""

from __future__ import annotations


class RallyCliError(Exception):
    """Base class for all rally-mcp errors."""


class ConfigError(RallyCliError):
    """Raised when configuration is missing or invalid."""


class ValidationError(RallyCliError, ValueError):
    """Raised when user-supplied input is malformed (a bad FormattedID or type name).

    Also subclasses ``ValueError`` so the edges that already catch that from
    ``types`` keep working; being a ``RallyCliError`` is what makes the CLI's
    ``except RallyCliError`` and the MCP ``_tool_errors`` wrapper translate it
    instead of letting a raw traceback escape.
    """


class TemplateError(RallyCliError):
    """Raised when a template cannot be found, parsed, or rendered."""


class RallyError(RallyCliError):
    """Raised when the Rally WSAPI returns an error.

    The WSAPI returns HTTP 200 even for logical failures, carrying the real
    problems in an ``Errors`` array inside the result wrapper. ``errors`` holds
    those messages; ``status_code`` is set for transport-level failures.
    """

    def __init__(
        self,
        message: str,
        *,
        errors: list[str] | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.errors = errors or []
        self.status_code = status_code

    def __str__(self) -> str:
        base = super().__str__()
        if self.errors:
            details = "\n".join(f"  - {e}" for e in self.errors)
            return f"{base}\n{details}"
        return base


class NotFoundError(RallyError):
    """Raised when a requested work item cannot be found."""
