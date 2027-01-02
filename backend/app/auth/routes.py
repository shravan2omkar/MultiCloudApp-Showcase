"""Authentication routes: OAuth (Google/GitHub), dev login, session and profile."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from flask import Blueprint, current_app, g, jsonify, redirect, request
from sqlalchemy import select

from ..config import Settings
from ..db import session_scope
from ..errors import AppError, ForbiddenError, NotFoundError, ValidationError
from ..models import OAuthState, User, utcnow
from ..schemas import (
    ActionTokenRequest,
    DevLoginRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    ResetPasswordRequest,
    parse_model,
)
from ..security.ratelimit import client_ip, enforce_rate_limit
from ..security.tokens import generate_token
from ..services.audit import record_audit
from ..services.email import email_status, send_email
from ..services.showcase import SHOWCASE_USER_EMAIL, ensure_showcase_user, is_showcase_user
from ..services.telemetry import record_product_event
from . import oauth
from .passwords import (
    PURPOSE_EMAIL_VERIFY,
    PURPOSE_PASSWORD_RESET,
    consume_action_token,
    hash_password,
    issue_action_token,
    revoke_user_sessions,
    validate_password,
    verify_password,
)
from .service import (
    as_utc,
    auth_context,
    clear_session_cookie,
    create_session,
    ip_rate_limit,
    json_no_store,
    origin_allowed,
    require_auth,
    set_session_cookie,
    upsert_dev_user,
    upsert_oauth_user,
    user_public_dict,
)

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

_DUMMY_PASSWORD_HASH: str | None = None


def _burn_password_check(password: str) -> None:
    """Spend comparable hashing work for unknown accounts to reduce timing leaks."""

    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = hash_password("dummy-password-not-used-anywhere")
    verify_password(password, _DUMMY_PASSWORD_HASH)


def _reserved_email(email: str) -> bool:
    return email == SHOWCASE_USER_EMAIL or email.endswith(".invalid")


def _error_payload(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


def _email_delivery_public(settings: Settings) -> dict[str, Any]:
    status = email_status(settings)
    # Never expose the sender address or provider credentials to anonymous users.
    return {
        "configured": bool(status["configured"]),
        "provider": status["provider"],
        "reason": status["reason"],
        "note": status["note"],
    }


def _auth_config(settings: Settings) -> dict[str, Any]:
    return {
        "password_auth_enabled": bool(getattr(settings, "password_auth_enabled", True)),
        "registration_enabled": bool(getattr(settings, "registration_enabled", True)),
        "demo_mode_enabled": bool(settings.demo_mode_enabled),
        "showcase_mode_enabled": bool(settings.showcase_mode_enabled),
        "email_delivery": _email_delivery_public(settings),
    }


def _settings() -> Settings:
    return current_app.extensions["settings"]


def _providers_status(settings: Settings) -> dict[str, bool]:
    return {
        "google": oauth.google_configured(settings),
        "github": oauth.github_configured(settings),
        "dev": bool(settings.dev_auth_enabled and not settings.is_production),
    }


def _safe_next(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return "/app"
    if len(raw) > 300 or not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return "/app"
    return raw


def _frontend_url(settings: Settings, path: str) -> str:
    return f"{settings.frontend_url.rstrip('/')}{path}"


def _new_state(provider: str, code_verifier: str | None = None) -> str:
    state = generate_token(24)
    target = _safe_next(request.args.get("next"))
    with session_scope(current_app.extensions["session_factory"]) as db:
        db.add(
            OAuthState(
                state=state,
                provider=provider,
                code_verifier=code_verifier,
                redirect_to=target,
                expires_at=utcnow() + timedelta(minutes=10),
            )
        )
    return state


def _consume_state(provider: str, state: str) -> tuple[str, str | None]:
    """Validate and consume a one-time OAuth state value."""
    if not state or len(state) > 200:
        raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        row = db.get(OAuthState, state)
        if row is None or row.provider != provider or row.used_at is not None:
            raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
        expires = as_utc(row.expires_at)
        if expires is None or expires <= utcnow():
            raise oauth.OAuthError("Sign-in session expired. Please try again.", code="state_invalid")
        row.used_at = utcnow()
        return _safe_next(row.redirect_to), row.code_verifier


@auth_bp.get("/providers")
def auth_providers():
    return jsonify({"providers": _providers_status(_settings())})


@auth_bp.get("/config")
def auth_config():
    return json_no_store(_auth_config(_settings()))


@auth_bp.get("/google/login")
def google_login():
    settings = _settings()
    ip_rate_limit("oauth_login", limit=60, window_seconds=300)
    if not oauth.google_configured(settings):
        return (
            jsonify(
                {
                    "error": {
                        "code": "oauth_not_configured",
                        "message": "Google sign-in is not configured on this server.",
                    }
                }
            ),
            503,
        )
    verifier, challenge = oauth.make_pkce_pair()
    state = _new_state("google", verifier)
    return redirect(oauth.google_authorize_url(settings, state, challenge))


@auth_bp.get("/github/login")
def github_login():
    settings = _settings()
    ip_rate_limit("oauth_login", limit=60, window_seconds=300)
    if not oauth.github_configured(settings):
        return (
            jsonify(
                {
                    "error": {
                        "code": "oauth_not_configured",
                        "message": "GitHub sign-in is not configured on this server.",
                    }
                }
            ),
            503,
        )
    state = _new_state("github")
    return redirect(oauth.github_authorize_url(settings, state))


def _complete_login(
    provider: str,
    *,
    sub: str,
    email: str,
    name: str,
    avatar_url: str | None,
    next_path: str,
) -> Any:
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        user = upsert_oauth_user(
            db,
            provider=provider,
            sub=sub,
            email=email,
            name=name,
            avatar_url=avatar_url,
            settings=settings,
        )
        raw_token, _session_row = create_session(db, user, settings=settings, request_obj=request)
        record_audit(
            db,
            action="auth.login",
            outcome="success",
            user=user,
            provider=provider,
            message=f"Signed in with {provider}.",
            details={"method": provider},
            ip_address=client_ip(request),
        )
        response = redirect(_frontend_url(settings, next_path))
        set_session_cookie(response, settings, raw_token)
        return response


def _oauth_failure_redirect(provider: str, error: AppError) -> Any:
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    try:
        with session_scope(factory) as db:
            record_audit(
                db,
                action="auth.login",
                outcome="failure",
                provider=provider,
                message=error.message,
                details={"method": provider, "code": getattr(error, "code", "oauth_failed")},
                ip_address=client_ip(request),
            )
    except Exception:  # noqa: BLE001
        logger.exception("Could not record OAuth failure audit")
    return redirect(_frontend_url(settings, f"/login?error={getattr(error, 'code', 'oauth_failed')}"))


@auth_bp.get("/google/callback")
def google_callback():
    provider = "google"
    settings = _settings()
    if not oauth.google_configured(settings):
        return redirect(_frontend_url(settings, "/login?error=oauth_not_configured"))
    if request.args.get("error"):
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("Google sign-in was cancelled or denied.", code="oauth_denied")
        )
    try:
        next_path, verifier = _consume_state(provider, request.args.get("state", ""))
        code = request.args.get("code", "")
        if not code:
            raise oauth.OAuthError("Google did not return an authorization code.", code="oauth_failed")
        if not verifier:
            raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
        tokens = oauth.exchange_google_code(settings, code, verifier)
        info = oauth.fetch_google_userinfo(settings, str(tokens.get("access_token", "")))
        if info.get("email_verified") is not True:
            raise oauth.OAuthError("Google account email is not verified.", code="email_unverified")
        return _complete_login(
            provider,
            sub=str(info.get("sub", "")),
            email=str(info.get("email", "")).lower(),
            name=str(info.get("name") or ""),
            avatar_url=str(info.get("picture") or "") or None,
            next_path=next_path,
        )
    except AppError as exc:
        return _oauth_failure_redirect(provider, exc)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected Google OAuth failure")
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("Google sign-in failed unexpectedly.", code="oauth_failed")
        )


@auth_bp.get("/github/callback")
def github_callback():
    provider = "github"
    settings = _settings()
    if not oauth.github_configured(settings):
        return redirect(_frontend_url(settings, "/login?error=oauth_not_configured"))
    if request.args.get("error"):
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("GitHub sign-in was cancelled or denied.", code="oauth_denied")
        )
    try:
        next_path, _verifier = _consume_state(provider, request.args.get("state", ""))
        code = request.args.get("code", "")
        if not code:
            raise oauth.OAuthError("GitHub did not return an authorization code.", code="oauth_failed")
        tokens = oauth.exchange_github_code(settings, code)
        identity = oauth.fetch_github_identity(settings, str(tokens.get("access_token", "")))
        return _complete_login(
            provider,
            sub=str(identity.get("sub", "")),
            email=str(identity.get("email", "")).lower(),
            name=str(identity.get("name") or ""),
            avatar_url=str(identity.get("avatar_url") or "") or None,
            next_path=next_path,
        )
    except AppError as exc:
        return _oauth_failure_redirect(provider, exc)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected GitHub OAuth failure")
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("GitHub sign-in failed unexpectedly.", code="oauth_failed")
        )


@auth_bp.post("/dev-login")
def dev_login():
    settings = _settings()
    if not (settings.dev_auth_enabled and not settings.is_production):
        raise NotFoundError("Development sign-in is disabled.")
    ip_rate_limit("dev_login", limit=30, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: DevLoginRequest = parse_model(DevLoginRequest, body)
    email = model.validated_email()
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        user = upsert_dev_user(db, email=email, name=model.name, settings=settings)
        raw_token, row = create_session(db, user, settings=settings, request_obj=request)
        record_audit(
            db,
            action="auth.login",
            outcome="success",
            user=user,
            message="Signed in with development login.",
            details={"method": "dev"},
            ip_address=client_ip(request),
        )
        record_product_event(db, "login_success", category="auth", path="/api/auth/dev-login")
        payload = {
            "authenticated": True,
            "user": user_public_dict(user),
            "csrf_token": row.csrf_token,
        }
    response = json_no_store(payload)
    set_session_cookie(response, settings, raw_token)
    return response


@auth_bp.post("/showcase-login")
def showcase_login():
    """Enter the shared read-only showcase workspace when enabled.

    This is not OAuth and never claims to be: the session belongs to a
    dedicated non-admin tenant with no provider credentials and every
    mutating API request is rejected for it.
    """

    settings = _settings()
    if not settings.showcase_mode_enabled:
        raise NotFoundError("Showcase sign-in is disabled.")
    if not origin_allowed(settings, request):
        raise ForbiddenError("Request origin is not allowed.", code="origin_not_allowed")
    ip_rate_limit("showcase_login", limit=30, window_seconds=300)
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        user = ensure_showcase_user(db)
        raw_token, row = create_session(db, user, settings=settings, request_obj=request)
        record_audit(
            db,
            action="auth.login",
            outcome="success",
            user=user,
            message="Entered the read-only public showcase workspace (no cloud account connected).",
            details={"method": "showcase", "read_only": True},
            ip_address=client_ip(request),
        )
        record_product_event(db, "showcase_session_started", category="demo", path="/api/auth/showcase-login")
        record_product_event(db, "demo_usage", category="demo", path="/api/auth/showcase-login")
        payload = {
            "authenticated": True,
            "user": user_public_dict(user),
            "csrf_token": row.csrf_token,
            "read_only": True,
            "showcase_mode_enabled": True,
        }
    response = json_no_store(payload)
    set_session_cookie(response, settings, raw_token)
    return response


def _ensure_allowed_origin(settings: Settings) -> None:
    if not origin_allowed(settings, request):
        raise ForbiddenError("Request origin is not allowed.", code="origin_not_allowed")


def _send_verification_email(settings: Settings, db, user: User) -> dict[str, Any]:
    raw = issue_action_token(
        db,
        user=user,
        purpose=PURPOSE_EMAIL_VERIFY,
        ttl=timedelta(hours=settings.email_verify_ttl_hours),
    )
    link = f"{settings.frontend_url.rstrip('/')}/verify-email?token={quote(raw)}"
    text = (
        "Confirm your email address for MultiCloud Control Center.\n\n"
        f"Open this link within {settings.email_verify_ttl_hours} hours:\n{link}\n\n"
        "If you did not create this account, ignore this email.\n"
    )
    return send_email(
        settings,
        to=user.email,
        subject="Verify your MultiCloud Control Center email",
        text=text,
    )


def _send_reset_email(settings: Settings, db, user: User) -> dict[str, Any]:
    raw = issue_action_token(
        db,
        user=user,
        purpose=PURPOSE_PASSWORD_RESET,
        ttl=timedelta(minutes=settings.password_reset_ttl_minutes),
    )
    link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={quote(raw)}"
    text = (
        "Reset your MultiCloud Control Center password.\n\n"
        f"Open this link within {settings.password_reset_ttl_minutes} minutes:\n{link}\n\n"
        "If you did not request a password reset, ignore this email; your password is unchanged.\n"
    )
    return send_email(
        settings,
        to=user.email,
        subject="Reset your MultiCloud Control Center password",
        text=text,
    )


def _verification_outcome(settings: Settings, result: dict[str, Any] | None) -> dict[str, Any]:
    if not email_status(settings)["configured"]:
        return {
            "available": False,
            "sent": False,
            "verified": False,
            "status": "not_configured",
            "message": (
                "Email delivery is not configured on this server. Your account works, but the email address "
                "remains unverified and no verification email was sent."
            ),
        }
    delivered = bool(result and result.get("delivered"))
    return {
        "available": True,
        "sent": delivered,
        "verified": False,
        "status": "sent" if delivered else "delivery_failed",
        "message": (
            "We sent a verification link to your email address."
            if delivered
            else "Your account was created, but the verification email could not be delivered. You can resend it from Settings."
        ),
    }


@auth_bp.post("/register")
def register():
    settings = _settings()
    if not getattr(settings, "password_auth_enabled", True):
        raise AppError("Password authentication is disabled on this server.", code="password_auth_disabled", status_code=503)
    if not getattr(settings, "registration_enabled", True):
        raise AppError("Self-service registration is disabled on this server.", code="registration_disabled", status_code=403)
    _ensure_allowed_origin(settings)
    ip_rate_limit("register_ip", limit=10, window_seconds=3600)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: RegisterRequest = parse_model(RegisterRequest, body)
    email = model.validated_email()
    if _reserved_email(email):
        raise ValidationError("This email address cannot be used for registration.", code="reserved_email")
    validate_password(model.password, settings=settings, email=email)
    enforce_rate_limit("register_email", email, limit=5, window_seconds=3600)
    factory = current_app.extensions["session_factory"]
    status = 201
    raw_token: str | None = None
    with session_scope(factory) as db:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None:
            record_audit(
                db,
                action="auth.register",
                outcome="failure",
                message="Registration rejected because an account already exists for this email.",
                details={"method": "password", "reason": "email_in_use"},
                ip_address=client_ip(request),
            )
            record_product_event(db, "register_failed", category="auth", path="/api/auth/register")
            payload = _error_payload(
                "email_in_use",
                "An account with this email already exists. Sign in or reset your password instead.",
            )
            status = 409
        else:
            now = utcnow()
            user = User(
                email=email,
                name=(model.name.strip() or email.split("@")[0])[:200],
                password_hash=hash_password(model.password),
                password_changed_at=now,
                email_verified=False,
                is_admin=False,
            )
            db.add(user)
            db.flush()
            raw_token, row = create_session(db, user, settings=settings, request_obj=request)
            record_audit(
                db,
                action="auth.register",
                outcome="success",
                user=user,
                message="Registered with email and password.",
                details={"method": "password", "email_delivery": email_status(settings)["provider"]},
                ip_address=client_ip(request),
            )
            record_product_event(db, "register_success", category="auth", path="/api/auth/register")
            result = None
            if email_status(settings)["configured"]:
                result = _send_verification_email(settings, db, user)
            verification = _verification_outcome(settings, result)
            payload = {
                "authenticated": True,
                "user": user_public_dict(user),
                "csrf_token": row.csrf_token,
                "read_only": False,
                "showcase_mode_enabled": bool(settings.showcase_mode_enabled),
                "email_delivery": _email_delivery_public(settings),
                "email_verification": verification,
            }
    response = json_no_store(payload, status)
    if raw_token is not None:
        set_session_cookie(response, settings, raw_token)
    return response


@auth_bp.post("/login")
def password_login():
    settings = _settings()
    if not getattr(settings, "password_auth_enabled", True):
        raise AppError("Password authentication is disabled on this server.", code="password_auth_disabled", status_code=503)
    _ensure_allowed_origin(settings)
    ip_rate_limit("password_login_ip", limit=30, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: LoginRequest = parse_model(LoginRequest, body)
    email = model.validated_email()
    enforce_rate_limit("password_login_email", email, limit=12, window_seconds=900)
    factory = current_app.extensions["session_factory"]
    status = 200
    raw_token: str | None = None
    with session_scope(factory) as db:
        user = db.scalar(select(User).where(User.email == email))
        valid = (
            user is not None
            and not _reserved_email(email)
            and bool(user.password_hash)
            and verify_password(model.password, user.password_hash)
        )
        if user is None or not user.password_hash:
            _burn_password_check(model.password)
        if not valid or user is None:
            record_audit(
                db,
                action="auth.login",
                outcome="failure",
                message="Password sign-in failed.",
                details={"method": "password", "reason": "invalid_credentials"},
                ip_address=client_ip(request),
            )
            record_product_event(db, "login_failed", category="auth", path="/api/auth/login")
            payload = _error_payload("invalid_credentials", "Email or password is incorrect.")
            status = 401
        else:
            raw_token, row = create_session(db, user, settings=settings, request_obj=request)
            record_audit(
                db,
                action="auth.login",
                outcome="success",
                user=user,
                message="Signed in with email and password.",
                details={"method": "password"},
                ip_address=client_ip(request),
            )
            record_product_event(db, "login_success", category="auth", path="/api/auth/login")
            payload = {
                "authenticated": True,
                "user": user_public_dict(user),
                "csrf_token": row.csrf_token,
                "read_only": False,
                "showcase_mode_enabled": bool(settings.showcase_mode_enabled),
                "email_delivery": _email_delivery_public(settings),
            }
    response = json_no_store(payload, status)
    if raw_token is not None:
        set_session_cookie(response, settings, raw_token)
    return response


@auth_bp.post("/verify-email")
def verify_email():
    settings = _settings()
    _ensure_allowed_origin(settings)
    ip_rate_limit("verify_email_ip", limit=30, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ActionTokenRequest = parse_model(ActionTokenRequest, body)
    factory = current_app.extensions["session_factory"]
    status = 200
    with session_scope(factory) as db:
        user = consume_action_token(db, raw_token=model.token, purpose=PURPOSE_EMAIL_VERIFY)
        if user is None:
            record_product_event(db, "email_verify_failed", category="auth", path="/api/auth/verify-email")
            payload = _error_payload(
                "invalid_token",
                "This verification link is invalid or has expired. Request a new one from Settings.",
            )
            status = 400
        else:
            user.email_verified = True
            user.email_verified_at = utcnow()
            record_audit(
                db,
                action="auth.email_verified",
                outcome="success",
                user=user,
                message="Email address verified.",
                details={"method": "email_link"},
                ip_address=client_ip(request),
            )
            record_product_event(db, "email_verified", category="auth", path="/api/auth/verify-email")
            payload = {"verified": True, "message": "Your email address is verified."}
    return json_no_store(payload, status)


@auth_bp.post("/resend-verification")
@require_auth
def resend_verification():
    settings = _settings()
    _ensure_allowed_origin(settings)
    ip_rate_limit("resend_verification_ip", limit=10, window_seconds=3600)
    if is_showcase_user(g.user):
        raise ForbiddenError("The showcase workspace has no email address to verify.", code="showcase_read_only")
    if g.user.email_verified:
        return json_no_store(
            {
                "sent": False,
                "already_verified": True,
                "message": "This email address is already verified.",
            }
        )
    if not email_status(settings)["configured"]:
        record_product_event(g.db, "email_verify_unavailable", category="auth", path="/api/auth/resend-verification")
        return json_no_store(
            _error_payload(
                "email_not_configured",
                "Email delivery is not configured on this server, so verification emails cannot be sent. "
                "Your account remains usable and is marked unverified.",
            ),
            503,
        )
    result = _send_verification_email(settings, g.db, g.user)
    delivered = bool(result.get("delivered"))
    record_product_event(g.db, "email_verification_requested", category="auth", path="/api/auth/resend-verification")
    return json_no_store(
        {
            "sent": delivered,
            "status": result.get("status"),
            "message": (
                "We sent a new verification link to your email address."
                if delivered
                else "The verification email could not be delivered right now. Please try again later."
            ),
        }
    )


@auth_bp.post("/forgot-password")
def forgot_password():
    settings = _settings()
    _ensure_allowed_origin(settings)
    ip_rate_limit("forgot_password_ip", limit=10, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ForgotPasswordRequest = parse_model(ForgotPasswordRequest, body)
    email = model.validated_email()
    enforce_rate_limit("forgot_password_email", email, limit=5, window_seconds=3600)
    factory = current_app.extensions["session_factory"]
    if not email_status(settings)["configured"]:
        with session_scope(factory) as db:
            record_product_event(
                db, "password_reset_unavailable", category="auth", path="/api/auth/forgot-password"
            )
        return json_no_store(
            _error_payload(
                "email_not_configured",
                "Password reset by email is unavailable because email delivery is not configured on this server. "
                "No email was sent.",
            ),
            503,
        )
    status = 200
    with session_scope(factory) as db:
        user = db.scalar(select(User).where(User.email == email))
        record_product_event(db, "password_reset_requested", category="auth", path="/api/auth/forgot-password")
        if user is None or _reserved_email(email) or is_showcase_user(user):
            # Same response as a successful request to avoid revealing accounts.
            payload = {
                "ok": True,
                "message": (
                    "If an account exists for that email, a password reset link has been sent. "
                    f"The link expires in {settings.password_reset_ttl_minutes} minutes."
                ),
            }
        else:
            result = _send_reset_email(settings, db, user)
            if not result.get("delivered"):
                record_audit(
                    db,
                    action="auth.password_reset_requested",
                    outcome="failure",
                    user=user,
                    message="Password reset email could not be delivered.",
                    details={"reason": "email_delivery_failed"},
                    ip_address=client_ip(request),
                )
                record_product_event(
                    db, "password_reset_delivery_failed", category="auth", path="/api/auth/forgot-password"
                )
                payload = _error_payload(
                    "email_delivery_failed",
                    "The password reset email could not be delivered right now. Please try again later.",
                )
                status = 502
            else:
                record_audit(
                    db,
                    action="auth.password_reset_requested",
                    outcome="success",
                    user=user,
                    message="Password reset email requested.",
                    details={"delivery": result.get("provider")},
                    ip_address=client_ip(request),
                )
                payload = {
                    "ok": True,
                    "message": (
                        "If an account exists for that email, a password reset link has been sent. "
                        f"The link expires in {settings.password_reset_ttl_minutes} minutes."
                    ),
                }
    return json_no_store(payload, status)


@auth_bp.post("/reset-password")
def reset_password():
    settings = _settings()
    _ensure_allowed_origin(settings)
    ip_rate_limit("reset_password_ip", limit=20, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ResetPasswordRequest = parse_model(ResetPasswordRequest, body)
    validate_password(model.password, settings=settings)
    factory = current_app.extensions["session_factory"]
    status = 200
    with session_scope(factory) as db:
        user = consume_action_token(db, raw_token=model.token, purpose=PURPOSE_PASSWORD_RESET)
        if user is None:
            record_product_event(db, "password_reset_failed", category="auth", path="/api/auth/reset-password")
            payload = _error_payload(
                "invalid_token",
                "This password reset link is invalid or has expired. Request a new one.",
            )
            status = 400
        else:
            now = utcnow()
            user.password_hash = hash_password(model.password)
            user.password_changed_at = now
            if not user.email_verified:
                user.email_verified = True
                user.email_verified_at = now
            revoked = revoke_user_sessions(db, user_id=user.id)
            record_audit(
                db,
                action="auth.password_reset",
                outcome="success",
                user=user,
                message="Password reset completed with a single-use email link; existing sessions were revoked.",
                details={"revoked_sessions": revoked},
                ip_address=client_ip(request),
            )
            record_product_event(db, "password_reset_completed", category="auth", path="/api/auth/reset-password")
            payload = {
                "ok": True,
                "signed_in": False,
                "revoked_sessions": revoked,
                "message": "Your password has been reset. Sign in with your new password.",
            }
    return json_no_store(payload, status)


@auth_bp.get("/me")
def me():
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    db = factory()
    try:
        loaded = auth_context(db, settings, request)
        if loaded is None:
            return json_no_store(
                {
                    "authenticated": False,
                    "user": None,
                    "csrf_token": None,
                    "providers": _providers_status(settings),
                    "demo_mode_enabled": bool(settings.demo_mode_enabled),
                    "showcase_mode_enabled": bool(settings.showcase_mode_enabled),
                    "password_auth_enabled": bool(getattr(settings, "password_auth_enabled", True)),
                    "registration_enabled": bool(getattr(settings, "registration_enabled", True)),
                    "email_delivery": _email_delivery_public(settings),
                    "read_only": False,
                    "authentication": {
                        "password": bool(getattr(settings, "password_auth_enabled", True)),
                        "oauth": _providers_status(settings),
                        "showcase": bool(settings.showcase_mode_enabled),
                    },
                }
            )
        user, session_row = loaded
        return json_no_store(
            {
                "authenticated": True,
                "user": user_public_dict(user),
                "csrf_token": session_row.csrf_token,
                "providers": _providers_status(settings),
                "demo_mode_enabled": bool(settings.demo_mode_enabled),
                "showcase_mode_enabled": bool(settings.showcase_mode_enabled),
                "password_auth_enabled": bool(getattr(settings, "password_auth_enabled", True)),
                "registration_enabled": bool(getattr(settings, "registration_enabled", True)),
                "email_delivery": _email_delivery_public(settings),
                "read_only": bool(is_showcase_user(user)),
                "authentication": {
                    "password": bool(getattr(settings, "password_auth_enabled", True)),
                    "oauth": _providers_status(settings),
                    "showcase": bool(settings.showcase_mode_enabled),
                },
            }
        )
    finally:
        db.close()


@auth_bp.post("/logout")
@require_auth
def logout():
    settings = _settings()
    g.session_row.revoked_at = utcnow()
    record_audit(
        g.db,
        action="auth.logout",
        outcome="success",
        user=g.user,
        message="Signed out.",
        ip_address=client_ip(request),
    )
    record_product_event(g.db, "logout", category="auth", path="/api/auth/logout")
    response = json_no_store({"ok": True})
    clear_session_cookie(response, settings)
    return response


@auth_bp.patch("/profile")
@require_auth
def update_profile():
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ProfileUpdateRequest = parse_model(ProfileUpdateRequest, body)
    g.user.name = model.name.strip()[:200]
    record_audit(
        g.db,
        action="profile.update",
        outcome="success",
        user=g.user,
        message="Profile updated.",
        ip_address=client_ip(request),
    )
    return json_no_store({"user": user_public_dict(g.user)})
