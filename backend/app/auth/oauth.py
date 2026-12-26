"""OAuth 2.0 helpers for Google and GitHub (authorization code flow)."""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode

import requests

from ..config import Settings
from ..errors import AppError

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
GITHUB_EMAILS_URL = "https://api.github.com/user/emails"


class OAuthError(AppError):
    status_code = 400
    code = "oauth_error"


def google_configured(settings: Settings) -> bool:
    return bool(settings.google_client_id and settings.google_client_secret and settings.oauth_redirect_uri("google"))


def github_configured(settings: Settings) -> bool:
    return bool(settings.github_client_id and settings.github_client_secret and settings.oauth_redirect_uri("github"))


def make_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def google_authorize_url(settings: Settings, state: str, code_challenge: str) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.oauth_redirect_uri("google"),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "online",
        "prompt": "select_account",
        "include_granted_scopes": "true",
    }
    return f"{GOOGLE_AUTHORIZE_URL}?{urlencode(params)}"


def github_authorize_url(settings: Settings, state: str) -> str:
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.oauth_redirect_uri("github"),
        "scope": "read:user user:email",
        "state": state,
        "allow_signup": "true",
    }
    return f"{GITHUB_AUTHORIZE_URL}?{urlencode(params)}"


def _raise_provider_exchange_error(provider: str, response: requests.Response | None = None) -> None:
    detail = ""
    if response is not None:
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = str(payload.get("error") or payload.get("error_description") or "")[:120]
        except ValueError:
            detail = ""
    message = f"{provider} sign-in could not be completed."
    if detail:
        message = f"{provider} sign-in could not be completed ({detail})."
    raise OAuthError(message, code="oauth_failed")


def exchange_google_code(settings: Settings, code: str, code_verifier: str) -> dict[str, Any]:
    try:
        response = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.oauth_redirect_uri("google"),
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
            headers={"Accept": "application/json"},
            timeout=settings.provider_read_timeout,
        )
    except requests.RequestException as exc:
        raise OAuthError("Google sign-in could not reach the token endpoint.", code="oauth_unreachable") from exc
    if response.status_code != 200:
        _raise_provider_exchange_error("Google", response)
    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("access_token"):
        _raise_provider_exchange_error("Google")
    return payload


def fetch_google_userinfo(settings: Settings, access_token: str) -> dict[str, Any]:
    try:
        response = requests.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            timeout=settings.provider_read_timeout,
        )
    except requests.RequestException as exc:
        raise OAuthError("Google sign-in could not reach the userinfo endpoint.", code="oauth_unreachable") from exc
    if response.status_code != 200:
        _raise_provider_exchange_error("Google", response)
    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("sub") or not payload.get("email"):
        _raise_provider_exchange_error("Google")
    return payload


def exchange_github_code(settings: Settings, code: str) -> dict[str, Any]:
    try:
        response = requests.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": settings.oauth_redirect_uri("github"),
            },
            headers={"Accept": "application/json"},
            timeout=settings.provider_read_timeout,
        )
    except requests.RequestException as exc:
        raise OAuthError("GitHub sign-in could not reach the token endpoint.", code="oauth_unreachable") from exc
    if response.status_code != 200:
        _raise_provider_exchange_error("GitHub", response)
    try:
        payload = response.json()
    except ValueError as exc:
        raise OAuthError("GitHub sign-in returned an unexpected response.", code="oauth_failed") from exc
    if not isinstance(payload, dict) or not payload.get("access_token"):
        _raise_provider_exchange_error("GitHub")
    return payload


def _github_get(settings: Settings, url: str, access_token: str) -> Any:
    try:
        response = requests.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=settings.provider_read_timeout,
        )
    except requests.RequestException as exc:
        raise OAuthError("GitHub sign-in could not reach the GitHub API.", code="oauth_unreachable") from exc
    if response.status_code != 200:
        _raise_provider_exchange_error("GitHub", response)
    try:
        return response.json()
    except ValueError as exc:
        raise OAuthError("GitHub sign-in returned an unexpected response.", code="oauth_failed") from exc


def fetch_github_identity(settings: Settings, access_token: str) -> dict[str, Any]:
    user_payload = _github_get(settings, GITHUB_USER_URL, access_token)
    if not isinstance(user_payload, dict) or not user_payload.get("id"):
        _raise_provider_exchange_error("GitHub")
    verified_email: str | None = None
    if user_payload.get("email"):
        emails = _github_get(settings, GITHUB_EMAILS_URL, access_token)
        if isinstance(emails, list):
            for entry in emails:
                if isinstance(entry, dict) and entry.get("verified") and entry.get("email"):
                    if entry.get("primary"):
                        verified_email = str(entry["email"])
                        break
                    verified_email = verified_email or str(entry["email"])
    if not verified_email:
        emails = _github_get(settings, GITHUB_EMAILS_URL, access_token)
        if isinstance(emails, list):
            for entry in emails:
                if isinstance(entry, dict) and entry.get("verified") and entry.get("email"):
                    if entry.get("primary"):
                        verified_email = str(entry["email"])
                        break
                    verified_email = verified_email or str(entry["email"])
    if not verified_email:
        raise OAuthError(
            "GitHub sign-in requires a verified email address on the account.",
            code="email_unverified",
        )
    return {
        "sub": str(user_payload["id"]),
        "email": verified_email.lower(),
        "name": str(user_payload.get("name") or user_payload.get("login") or ""),
        "avatar_url": user_payload.get("avatar_url"),
    }
