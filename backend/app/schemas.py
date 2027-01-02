"""Pydantic request schemas. Responses are plain dicts built explicitly."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from .errors import ValidationError

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CredentialsConnectRequest(StrictModel):
    provider: Literal["aws", "gcp", "oci"]
    label: str = Field(default="", max_length=80)
    credentials: dict[str, Any]


class PlanRequest(StrictModel):
    provider: Literal["aws", "gcp", "oci"]
    spec: dict[str, Any]


class ConfirmCreateRequest(StrictModel):
    confirmation_token: str = Field(min_length=20, max_length=256)
    idempotency_key: str | None = Field(default=None, max_length=128)

    def validated_idempotency_key(self) -> str | None:
        if self.idempotency_key is None:
            return None
        if not _IDEMPOTENCY_RE.match(self.idempotency_key):
            raise ValidationError(
                "idempotency_key must be 8-128 characters using letters, digits, '.', '_', ':', '-'."
            )
        return self.idempotency_key


class InstanceActionRequest(StrictModel):
    provider: Literal["aws", "gcp", "oci"]
    external_id: str = Field(min_length=3, max_length=255)
    action: Literal["start", "stop", "reboot", "terminate"]
    confirm: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)

    def validated_idempotency_key(self) -> str | None:
        if self.idempotency_key is None:
            return None
        if not _IDEMPOTENCY_RE.match(self.idempotency_key):
            raise ValidationError(
                "idempotency_key must be 8-128 characters using letters, digits, '.', '_', ':', '-'."
            )
        return self.idempotency_key


class ProfileUpdateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=120)


class DevLoginRequest(StrictModel):
    email: str = Field(min_length=5, max_length=320)
    name: str = Field(default="Dev User", max_length=120)

    def validated_email(self) -> str:
        email = self.email.lower()
        if not _EMAIL_RE.match(email):
            raise ValidationError("A valid email address is required.")
        return email


class PasswordModel(BaseModel):
    # Passwords must be preserved byte-for-byte (no implicit trimming).
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


def _validated_email(raw: str) -> str:
    email = raw.strip().lower()
    if not email or len(email) > 320 or not _EMAIL_RE.match(email):
        raise ValidationError("A valid email address is required.", code="invalid_email")
    return email


class RegisterRequest(PasswordModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    name: str = Field(default="", max_length=120)

    def validated_email(self) -> str:
        return _validated_email(self.email)


class LoginRequest(PasswordModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=256)

    def validated_email(self) -> str:
        return _validated_email(self.email)


class ActionTokenRequest(StrictModel):
    token: str = Field(min_length=20, max_length=256)


class ForgotPasswordRequest(StrictModel):
    email: str = Field(min_length=5, max_length=320)

    def validated_email(self) -> str:
        return _validated_email(self.email)


class ResetPasswordRequest(PasswordModel):
    token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=1, max_length=256)


class DemoSeedRequest(StrictModel):
    provider: Literal["aws", "gcp", "oci"] | None = None


def parse_model(model: type[BaseModel], payload: Any) -> Any:
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")
    try:
        return model.model_validate(payload)
    except PydanticValidationError as exc:
        fields = []
        for error in exc.errors()[:8]:
            location = ".".join(str(part) for part in error.get("loc", ()))
            if error.get("type") == "extra_forbidden":
                fields.append({"field": location, "message": "Unexpected field."})
            else:
                fields.append({"field": location, "message": "Invalid or missing value."})
        raise ValidationError("Request validation failed.", details=fields) from exc
