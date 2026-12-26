"""Shared pytest fixtures. All provider SDK calls are mocked; no real cloud access."""

from __future__ import annotations

import base64

import pytest

from app import create_app
from app.config import Settings


def make_settings(**overrides) -> Settings:
    defaults = dict(
        environment="testing",
        testing=True,
        secret_key="test-secret-key",
        credential_master_key=base64.b64encode(b"k" * 32).decode(),
        database_url="sqlite+pysqlite:///:memory:",
        frontend_url="http://localhost:5000",
        backend_url="http://localhost:5000",
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        cookie_samesite="Lax",
        dev_auth_enabled=True,
        demo_mode_enabled=True,
        rate_limit_enabled=False,
        auto_create_schema=True,
        aws_allowed_regions=["ap-south-1", "us-east-1"],
        aws_verified_account_ids=[],
        gcp_verified_project_ids=[],
        google_client_id="",
        google_client_secret="",
        github_client_id="",
        github_client_secret="",
        trust_proxy=False,
    )
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def app(settings):
    application = create_app(settings)
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def login_user(client, email: str = "owner@example.com", name: str = "Test Owner") -> dict:
    response = client.post("/api/auth/dev-login", json={"email": email, "name": name})
    assert response.status_code == 200, response.get_data(as_text=True)
    payload = response.get_json()
    return {
        "csrf": payload["csrf_token"],
        "user": payload["user"],
        "headers": {"X-CSRF-Token": payload["csrf_token"]},
    }


def aws_credentials() -> dict:
    return {
        "aws_access_key_id": "AKIAIOSFODNN7EXAMPLE",
        "aws_secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    }
