"""Application error types and JSON error helpers."""

from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None,
                 details: dict | list | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details

    def to_dict(self) -> dict:
        payload: dict = {"error": {"code": self.code, "message": self.message}}
        if self.details is not None:
            payload["error"]["details"] = self.details
        return payload


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limited"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class PolicyBlockedError(AppError):
    status_code = 403
    code = "policy_blocked"


class CredentialError(AppError):
    status_code = 400
    code = "credential_invalid"


class ProviderError(AppError):
    """Sanitized error coming from a cloud provider adapter."""

    def __init__(self, message: str, *, code: str = "provider_error", status_code: int = 502,
                 provider: str | None = None, retryable: bool = False):
        super().__init__(message, code=code, status_code=status_code)
        self.provider = provider
        self.retryable = retryable

    def to_dict(self) -> dict:
        payload = super().to_dict()
        if self.provider:
            payload["error"]["provider"] = self.provider
        payload["error"]["retryable"] = self.retryable
        return payload
