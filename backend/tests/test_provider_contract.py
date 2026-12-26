"""Provider registry and configuration guard tests."""

from __future__ import annotations

import pytest
from test_policy import make_settings

from app.config import Settings
from app.providers import build_providers, get_provider
from app.providers.aws import AwsProvider
from app.providers.gcp import GcpProvider
from app.providers.oci import OciProvider


def test_registry_builds_all_three_providers():
    providers = build_providers(make_settings())
    assert set(providers) == {"aws", "gcp", "oci"}
    assert isinstance(providers["aws"], AwsProvider)
    assert isinstance(providers["gcp"], GcpProvider)
    assert isinstance(providers["oci"], OciProvider)
    for provider_id, provider in providers.items():
        assert provider.provider_id == provider_id
        assert provider.display_name


def test_registry_rejects_unknown_provider():
    assert get_provider(build_providers(make_settings()), "azure") is None


def _clear_settings_env(monkeypatch):
    prefix_terms = (
        "FLASK_SECRET_KEY",
        "CREDENTIAL_MASTER_KEY",
        "DATABASE_URL",
        "ENVIRONMENT",
        "APP_ENV",
        "TESTING",
        "CORS_ORIGINS",
        "BACKEND_URL",
        "FRONTEND_URL",
        "COOKIE_SECURE",
        "COOKIE_SAMESITE",
        "DEV_AUTH_ENABLED",
        "RATE_LIMIT_ENABLED",
        "AUTO_CREATE_SCHEMA",
    )
    for name in prefix_terms:
        monkeypatch.delenv(name, raising=False)


def test_production_requires_secure_settings(monkeypatch):
    _clear_settings_env(monkeypatch)
    with pytest.raises(RuntimeError):
        Settings.from_env()


def test_config_from_env_validates_master_key(monkeypatch):
    import base64

    _clear_settings_env(monkeypatch)
    monkeypatch.setenv("FLASK_SECRET_KEY", "x" * 64)
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("CREDENTIAL_MASTER_KEY", "not-base64!!")
    settings = Settings.from_env()
    with pytest.raises(RuntimeError):
        settings.validate_master_key()

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CREDENTIAL_MASTER_KEY", base64.b64encode(b"a" * 32).decode())
    settings = Settings.from_env()
    assert settings.environment == "production"
    assert settings.cookie_secure is True
    assert settings.dev_auth_enabled is False
    assert settings.rate_limit_enabled is True


def test_config_auto_create_schema_only_in_dev_or_test():
    assert make_settings(environment="testing", testing=True, auto_create_schema=True).auto_create_schema is True
    assert make_settings(environment="production", testing=False).auto_create_schema is False
    assert make_settings(environment="production", testing=False).is_production is True
