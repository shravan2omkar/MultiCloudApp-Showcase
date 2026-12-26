"""Shared provider helpers for sanitised errors."""

from __future__ import annotations

from typing import Any

from ..errors import CredentialError, NotFoundError, ProviderError


def clean_message(exc: BaseException, limit: int = 400) -> str:
    text = str(exc) or exc.__class__.__name__
    return text[:limit]


def aws_error(exc: Exception) -> Exception:
    response = getattr(exc, "response", None) or {}
    error = response.get("Error", {}) if isinstance(response, dict) else {}
    code = str(error.get("Code", exc.__class__.__name__))
    message = str(error.get("Message", "") or clean_message(exc))
    lowered = code.lower()
    if any(token in lowered for token in ("invalidclienttokenid", "signaturedoesnotmatch", "authfailure", "unrecognizedclient", "expiredtoken", "invalidaccesskeyid")):
        return CredentialError("AWS rejected the provided credentials. Check the access key, secret and optional session token.")
    if "notfound" in lowered or "invalidinstanceid" in lowered or "invalidamiid" in lowered:
        return NotFoundError(f"AWS resource was not found: {message}", code="aws_resource_not_found")
    status = 403 if any(t in lowered for t in ("accessdenied", "unauthorized", "forbidden")) else 502
    if lowered in {"throttling", "requestlimitexceeded", "slowdown"} or lowered.startswith("5"):
        status = 503
    retryable = lowered in {"throttling", "requestlimitexceeded", "serviceunavailable", "internalserviceserror"} or lowered.startswith("5")
    return ProviderError(
        f"AWS API error ({code}): {message}",
        code=f"aws_{lowered}",
        status_code=status,
        provider="aws",
        retryable=retryable,
    )


def gcp_error(exc: Exception) -> Exception:
    try:
        from google.api_core import exceptions as gcp_exc
    except Exception:  # pragma: no cover - dependency present in production
        gcp_exc = None  # type: ignore[assignment]
    name = exc.__class__.__name__
    message = clean_message(exc)
    if gcp_exc is not None:
        if isinstance(exc, (gcp_exc.Unauthenticated, gcp_exc.Forbidden, gcp_exc.PermissionDenied)):
            if isinstance(exc, gcp_exc.Unauthenticated):
                return CredentialError("Google Cloud rejected the service account credentials.")
            return ProviderError(f"GCP permission denied: {message}", code="gcp_permission_denied", status_code=403, provider="gcp")
        if isinstance(exc, gcp_exc.NotFound):
            return NotFoundError(f"GCP resource was not found: {message}", code="gcp_not_found")
        if isinstance(exc, (gcp_exc.TooManyRequests, gcp_exc.ResourceExhausted)):
            return ProviderError(f"GCP quota or rate limit exceeded: {message}", code="gcp_quota_exceeded", status_code=429, provider="gcp", retryable=True)
        if isinstance(exc, gcp_exc.ServiceUnavailable):
            return ProviderError(f"GCP service unavailable: {message}", code="gcp_unavailable", status_code=503, provider="gcp", retryable=True)
        if isinstance(exc, gcp_exc.DeadlineExceeded):
            return ProviderError("GCP API request timed out.", code="gcp_timeout", status_code=504, provider="gcp", retryable=True)
    return ProviderError(f"GCP API error ({name}): {message}", code="gcp_provider_error", status_code=502, provider="gcp")


def oci_error(exc: Exception) -> Exception:
    code = str(getattr(exc, "code", "") or exc.__class__.__name__)
    message = str(getattr(exc, "message", "") or clean_message(exc))
    status = int(getattr(exc, "status", 502) or 502)
    lowered = code.lower()
    if lowered in {"notauthenticated", "notauthorized"} or status == 401:
        if lowered == "notauthenticated":
            return CredentialError("Oracle Cloud rejected the API key credentials.")
    if lowered == "notauthorized" or status == 403:
        return ProviderError(f"OCI permission denied ({code}): {message}", code="oci_permission_denied", status_code=403, provider="oci")
    if status == 404 or lowered in {"notfound"}:
        return NotFoundError(f"OCI resource was not found: {message}", code="oci_not_found")
    if "outofhostcapacity" in lowered or "out of host capacity" in message.lower():
        return ProviderError(
            "Oracle Cloud has no Always Free capacity available for this shape in this availability domain. "
            "Try again later or choose another availability domain; the app will not upgrade or switch to a paid shape.",
            code="out_of_capacity",
            status_code=409,
            provider="oci",
            retryable=True,
        )
    if lowered in {"limitexceeded", "quotaexceeded"} or status == 429:
        return ProviderError(f"OCI quota or limit exceeded ({code}): {message}", code="oci_quota_exceeded", status_code=429, provider="oci", retryable=False)
    if status >= 500:
        return ProviderError(f"OCI service error ({code}): {message}", code="oci_provider_error", status_code=503, provider="oci", retryable=True)
    return ProviderError(f"OCI API error ({code}): {message}", code="oci_provider_error", status_code=502, provider="oci")


def ensure_allowed(policy_decision: dict[str, Any] | None) -> None:
    from ..errors import PolicyBlockedError

    if not isinstance(policy_decision, dict) or policy_decision.get("allowed") is not True:
        raise PolicyBlockedError("Provisioning was blocked by the free-tier policy engine.")
