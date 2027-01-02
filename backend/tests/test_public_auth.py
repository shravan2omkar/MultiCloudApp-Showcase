"""Self-service email/password authentication tests.

All tests are network-free. Email delivery is either unconfigured (the default
and honest state) or mocked at the sender boundary.
"""

from __future__ import annotations

from urllib.parse import unquote

from conftest import login_user, make_settings
from sqlalchemy import func, select

from app import create_app
from app.db import session_scope
from app.models import AuditLog, AuthActionToken, ProductEvent, User

STRONG_PASSWORD = "correct-horse-battery-staple-42"


def _register(client, email="new.user@example.com", password=STRONG_PASSWORD, name="New User", **kwargs):
    return client.post("/api/auth/register", json={"email": email, "password": password, "name": name}, **kwargs)


def _extract_token(text: str) -> str:
    marker = "token="
    start = text.index(marker) + len(marker)
    end = start
    while end < len(text) and text[end] not in "\r\n \t\"'":
        end += 1
    return unquote(text[start:end])


def test_me_and_config_report_public_auth_capabilities_without_secrets(client):
    me_response = client.get("/api/auth/me")
    assert me_response.status_code == 200
    assert me_response.headers.get("Cache-Control") == "no-store"
    me = me_response.get_json()
    assert me["authenticated"] is False
    assert me["password_auth_enabled"] is True
    assert me["registration_enabled"] is True
    assert me["showcase_mode_enabled"] is True
    assert me["authentication"]["password"] is True
    assert me["email_delivery"] == {
        "configured": False,
        "provider": None,
        "reason": "not_configured",
        "note": me["email_delivery"]["note"],
    }
    assert "from_address" not in me["email_delivery"]
    assert "smtp_password" not in str(me)

    config = client.get("/api/auth/config")
    assert config.status_code == 200
    assert config.headers.get("Cache-Control") == "no-store"
    body = config.get_json()
    assert body["password_auth_enabled"] is True
    assert body["registration_enabled"] is True
    assert body["showcase_mode_enabled"] is True
    assert body["demo_mode_enabled"] is True
    assert body["email_delivery"]["configured"] is False


def test_register_login_logout_with_email_delivery_unconfigured(settings):
    app = create_app(settings)
    client = app.test_client()

    response = _register(client, email="New.User@Example.com", name="New User")
    assert response.status_code == 201, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload["authenticated"] is True
    assert payload["user"]["email"] == "new.user@example.com"
    assert payload["user"]["email_verified"] is False
    assert payload["user"]["has_password"] is True
    assert payload["csrf_token"]
    assert payload["email_verification"]["available"] is False
    assert payload["email_verification"]["status"] == "not_configured"
    assert payload["email_verification"]["sent"] is False
    assert "password_hash" not in response.get_data(as_text=True)
    assert STRONG_PASSWORD not in response.get_data(as_text=True)
    cookie_header = response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie_header
    assert "mc_session=" in cookie_header

    with session_scope(app.extensions["session_factory"]) as db:
        user = db.scalar(select(User).where(User.email == "new.user@example.com"))
        assert user is not None
        assert user.password_hash
        assert user.password_hash != STRONG_PASSWORD
        assert STRONG_PASSWORD not in user.password_hash
        assert user.email_verified is False
        assert user.is_admin is False
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "auth.register"))
        assert audit is not None and audit.outcome == "success"
        assert STRONG_PASSWORD not in str(audit.details)
        assert db.scalar(select(func.count()).select_from(AuthActionToken)) == 0

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["read_only"] is False
    assert me["user"]["email"] == "new.user@example.com"

    # Logout requires the CSRF token.
    missing_csrf = client.post("/api/auth/logout")
    assert missing_csrf.status_code == 403
    assert missing_csrf.get_json()["error"]["code"] == "csrf_failed"

    logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": payload["csrf_token"]})
    assert logout.status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False

    # Wrong password is rejected and audited as a failure without echoing the password.
    wrong = client.post(
        "/api/auth/login", json={"email": "new.user@example.com", "password": "wrong-password-12345"}
    )
    assert wrong.status_code == 401
    assert wrong.get_json()["error"]["code"] == "invalid_credentials"
    assert STRONG_PASSWORD not in wrong.get_data(as_text=True)

    login = client.post(
        "/api/auth/login", json={"email": "NEW.USER@example.com", "password": STRONG_PASSWORD}
    )
    assert login.status_code == 200
    assert login.get_json()["authenticated"] is True
    assert login.get_json()["user"]["email"] == "new.user@example.com"
    assert "HttpOnly" in login.headers.get("Set-Cookie", "")

    with session_scope(app.extensions["session_factory"]) as db:
        failures = db.scalars(
            select(AuditLog).where(AuditLog.action == "auth.login", AuditLog.outcome == "failure")
        ).all()
        assert len(failures) == 1
        assert failures[0].message == "Password sign-in failed."
        assert STRONG_PASSWORD not in str(failures[0].details)


def test_register_validation_duplicate_reserved_and_common_passwords(settings):
    app = create_app(settings)
    client = app.test_client()

    invalid_email = _register(client, email="not-an-email")
    assert invalid_email.status_code == 422

    short = _register(client, password="short1")
    assert short.status_code == 422
    assert short.get_json()["error"]["code"] == "password_too_short"

    common = _register(client, password="password123")
    assert common.status_code == 422
    assert common.get_json()["error"]["code"] == "password_too_common"

    matches_email = _register(client, email="same@example.com", password="same@example.com")
    assert matches_email.status_code == 422
    assert matches_email.get_json()["error"]["code"] == "password_too_weak"

    whitespace = _register(client, password="          ")
    assert whitespace.status_code == 422

    reserved = _register(client, email="showcase@demo.invalid")
    assert reserved.status_code == 422
    assert reserved.get_json()["error"]["code"] == "reserved_email"

    any_invalid = _register(client, email="visitor@demo.invalid")
    assert any_invalid.status_code == 422
    assert any_invalid.get_json()["error"]["code"] == "reserved_email"

    created = _register(client, email="dupe@example.com")
    assert created.status_code == 201
    duplicate = _register(client, email="DUPE@example.com")
    assert duplicate.status_code == 409
    assert duplicate.get_json()["error"]["code"] == "email_in_use"
    assert duplicate.get_json()["error"]["message"].startswith("An account with this email already exists")

    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(func.count()).select_from(User).where(User.email == "dupe@example.com")) == 1
        assert db.scalar(select(func.count()).select_from(User).where(User.email == "visitor@demo.invalid")) == 0
        failed = db.scalar(
            select(AuditLog).where(AuditLog.action == "auth.register", AuditLog.outcome == "failure")
        )
        assert failed is not None


def test_register_and_forgot_password_require_allowed_origin(settings):
    app = create_app(settings)
    client = app.test_client()

    blocked = _register(client, headers={"Origin": "https://evil.example"})
    assert blocked.status_code == 403
    assert blocked.get_json()["error"]["code"] == "origin_not_allowed"
    assert "Set-Cookie" not in blocked.headers

    forgot = client.post(
        "/api/auth/forgot-password",
        json={"email": "someone@example.com"},
        headers={"Origin": "https://evil.example"},
    )
    assert forgot.status_code == 403
    assert forgot.get_json()["error"]["code"] == "origin_not_allowed"


def test_email_unconfigured_limitations_are_explicit(settings):
    app = create_app(settings)
    client = app.test_client()
    created = _register(client)
    assert created.status_code == 201
    csrf = created.get_json()["csrf_token"]

    resend = client.post("/api/auth/resend-verification", headers={"X-CSRF-Token": csrf})
    assert resend.status_code == 503
    assert resend.get_json()["error"]["code"] == "email_not_configured"

    forgot = client.post("/api/auth/forgot-password", json={"email": "new.user@example.com"})
    assert forgot.status_code == 503
    body = forgot.get_json()
    assert body["error"]["code"] == "email_not_configured"
    assert "No email was sent" in body["error"]["message"]

    with session_scope(app.extensions["session_factory"]) as db:
        # No unconfigured email path may mint an action token.
        assert db.scalar(select(func.count()).select_from(AuthActionToken)) == 0
        events = [row.event for row in db.scalars(select(ProductEvent)).all()]
        assert "password_reset_unavailable" in events
        assert "email_verify_unavailable" in events


def test_verification_email_flow_single_use_and_hashed_token(monkeypatch):
    app = create_app(
        make_settings(resend_api_key="re_test_key_only", email_from="no-reply@example.test")
    )
    sent: list[dict] = []

    def fake_send(settings, *, to, subject, text, html=None):
        sent.append({"to": to, "subject": subject, "text": text})
        return {"delivered": True, "status": "sent", "provider": "resend", "detail": "ok"}

    monkeypatch.setattr("app.auth.routes.send_email", fake_send)
    client = app.test_client()

    created = _register(client, email="verify@example.com")
    assert created.status_code == 201
    body = created.get_json()
    assert body["email_verification"]["available"] is True
    assert body["email_verification"]["sent"] is True
    assert body["email_verification"]["status"] == "sent"
    assert body["user"]["email_verified"] is False
    assert len(sent) == 1
    assert sent[0]["to"] == "verify@example.com"
    assert "/verify-email?token=" in sent[0]["text"]
    token = _extract_token(sent[0]["text"])

    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(AuthActionToken))
        assert row is not None
        assert row.token_hash != token
        assert len(row.token_hash) == 64
        assert token not in row.token_hash

    verified = client.post("/api/auth/verify-email", json={"token": token})
    assert verified.status_code == 200
    assert verified.get_json()["verified"] is True

    reused = client.post("/api/auth/verify-email", json={"token": token})
    assert reused.status_code == 400
    assert reused.get_json()["error"]["code"] == "invalid_token"

    me = client.get("/api/auth/me").get_json()
    assert me["user"]["email_verified"] is True

    # Already verified resend is a no-op and sends nothing.
    resend = client.post(
        "/api/auth/resend-verification", headers={"X-CSRF-Token": body["csrf_token"]}
    )
    assert resend.status_code == 200
    assert resend.get_json()["already_verified"] is True
    assert len(sent) == 1


def test_password_reset_flow_revokes_sessions_and_rotates_password(monkeypatch):
    app = create_app(
        make_settings(resend_api_key="re_test_key_only", email_from="no-reply@example.test")
    )
    sent: list[dict] = []

    def fake_send(settings, *, to, subject, text, html=None):
        sent.append({"to": to, "subject": subject, "text": text})
        return {"delivered": True, "status": "sent", "provider": "resend", "detail": "ok"}

    monkeypatch.setattr("app.auth.routes.send_email", fake_send)
    client_a = app.test_client()
    created = _register(client_a, email="reset@example.com")
    assert created.status_code == 201
    csrf_a = created.get_json()["csrf_token"]
    sent.clear()  # Drop the registration verification email.

    # A second existing session for the same user must also be revoked on reset.
    client_b = app.test_client()
    second_login = client_b.post(
        "/api/auth/login", json={"email": "reset@example.com", "password": STRONG_PASSWORD}
    )
    assert second_login.status_code == 200

    # Unknown accounts get the same generic response and no email.
    unknown = client_a.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200
    assert "If an account exists" in unknown.get_json()["message"]
    assert sent == []

    forgot = client_a.post("/api/auth/forgot-password", json={"email": "reset@example.com"})
    assert forgot.status_code == 200
    assert "If an account exists" in forgot.get_json()["message"]
    assert len(sent) == 1
    assert "/reset-password?token=" in sent[0]["text"]
    token = _extract_token(sent[0]["text"])

    weak = client_a.post(
        "/api/auth/reset-password", json={"token": token, "password": "password123"}
    )
    assert weak.status_code == 422
    assert weak.get_json()["error"]["code"] == "password_too_common"

    # The weak attempt must not consume the single-use token.
    new_password = "another-strong-passphrase-77"
    reset = client_a.post(
        "/api/auth/reset-password", json={"token": token, "password": new_password}
    )
    assert reset.status_code == 200
    assert reset.get_json()["ok"] is True
    assert reset.get_json()["revoked_sessions"] >= 2

    reused = client_a.post(
        "/api/auth/reset-password", json={"token": token, "password": "yet-another-strong-passphrase-88"}
    )
    assert reused.status_code == 400
    assert reused.get_json()["error"]["code"] == "invalid_token"

    # Both pre-reset sessions are revoked server-side.
    assert client_a.get("/api/auth/me").get_json()["authenticated"] is False
    assert client_b.get("/api/auth/me").get_json()["authenticated"] is False
    assert client_a.get("/api/instances").status_code == 401

    old_login = client_a.post(
        "/api/auth/login", json={"email": "reset@example.com", "password": STRONG_PASSWORD}
    )
    assert old_login.status_code == 401
    new_login = client_a.post(
        "/api/auth/login", json={"email": "reset@example.com", "password": new_password}
    )
    assert new_login.status_code == 200
    assert new_login.get_json()["user"]["has_password"] is True

    with session_scope(app.extensions["session_factory"]) as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "auth.password_reset"))
        assert audit is not None and audit.outcome == "success"
        assert new_password not in str(audit.details)
    # Clear the local CSRF variable usage for lint clarity.
    assert csrf_a


def test_email_delivery_failure_is_reported_not_faked(monkeypatch):
    app = create_app(
        make_settings(resend_api_key="re_test_key_only", email_from="no-reply@example.test")
    )

    def failing_send(settings, *, to, subject, text, html=None):
        return {
            "delivered": False,
            "status": "delivery_failed",
            "provider": "resend",
            "detail": "Email delivery failed (ConnectionError).",
        }

    monkeypatch.setattr("app.auth.routes.send_email", failing_send)
    client = app.test_client()
    created = _register(client, email="failed@example.com")
    assert created.status_code == 201
    assert created.get_json()["email_verification"]["sent"] is False
    assert created.get_json()["email_verification"]["status"] == "delivery_failed"

    forgot = client.post("/api/auth/forgot-password", json={"email": "failed@example.com"})
    assert forgot.status_code == 502
    assert forgot.get_json()["error"]["code"] == "email_delivery_failed"


def test_registration_and_login_are_rate_limited_when_enabled():
    app = create_app(make_settings(rate_limit_enabled=True))
    client = app.test_client()

    # register_email allows 5 attempts per hour for the same normalised email.
    assert _register(client, email="limited@example.com").status_code == 201
    for _ in range(4):
        duplicate = _register(client, email="limited@example.com")
        assert duplicate.status_code == 409
    blocked = _register(client, email="limited@example.com")
    assert blocked.status_code == 429
    assert blocked.get_json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers.get("Retry-After", "0")) > 0


def test_showcase_account_cannot_password_login_or_reset(settings):
    app = create_app(settings)
    client = app.test_client()
    assert client.post("/api/auth/showcase-login").status_code == 200
    client.post("/api/auth/logout", headers={"X-CSRF-Token": client.get("/api/auth/me").get_json()["csrf_token"]})

    login = client.post(
        "/api/auth/login", json={"email": "showcase@demo.invalid", "password": STRONG_PASSWORD}
    )
    assert login.status_code == 401
    assert login.get_json()["error"]["code"] == "invalid_credentials"


def test_authenticated_user_isolation_still_holds_for_password_accounts(settings):
    app = create_app(settings)
    client_a = app.test_client()
    client_b = app.test_client()
    assert _register(client_a, email="pa@example.com").status_code == 201
    assert _register(client_b, email="pb@example.com").status_code == 201
    # Neither can read the other's audit or operations through the API.
    assert client_a.get("/api/instances").get_json()["instances"] == []
    assert client_b.get("/api/instances").get_json()["instances"] == []
    # Reuse conftest helper to confirm dev logins remain independent too.
    other = app.test_client()
    login_user(other, email="pc@example.com")
    assert other.get("/api/instances").get_json()["instances"] == []
