"""Project exceptions (Week 1, Day 6).

Every error carries a stable machine-readable `code` and an HTTP status, so the API layer
(Week 3+) can map any AgentError to a response without per-error special cases, and the
persist node can store `code` in run/guardrail records.
"""

from __future__ import annotations

from typing import Any


class AgentError(Exception):
    code = "agent_error"
    http_status = 500

    def __init__(self, message: str = "", *, details: dict[str, Any] | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class ConfigError(AgentError):
    code = "config_error"


class InputRejected(AgentError):
    """Input guardrail blocked the question (injection, disallowed request)."""

    code = "input_rejected"
    http_status = 400


class PermissionDenied(AgentError):
    """The user's role/scope does not allow the requested tables or regions."""

    code = "permission_denied"
    http_status = 403


class SQLValidationError(AgentError):
    """Generated SQL failed the validator. `violations` are rule ids, e.g. blocked_column:email."""

    code = "sql_validation_failed"
    http_status = 422

    def __init__(self, violations: list[str], *, details: dict[str, Any] | None = None):
        self.violations = list(violations)
        super().__init__("; ".join(self.violations) or "sql validation failed", details=details)


class SQLExecutionError(AgentError):
    code = "sql_execution_failed"
    http_status = 502


class BudgetExceededError(AgentError):
    """Per-run gateway budget exhausted."""

    code = "budget_exceeded"
    http_status = 429


class GatewayError(AgentError):
    """Gateway or provider failure after fallback was tried."""

    code = "gateway_error"
    http_status = 502


class ApprovalRejected(AgentError):
    """A human rejected the paused run."""

    code = "approval_rejected"
    http_status = 409


class RateLimitedError(AgentError):
    """Every candidate model for the tier is over its local requests-per-minute limit."""

    code = "rate_limited"
    http_status = 429
