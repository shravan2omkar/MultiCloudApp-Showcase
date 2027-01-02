"""Application configuration loaded only from environment variables."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc


def _csv(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


@dataclass
class Settings:
    environment: str = "development"
    testing: bool = False
    secret_key: str = ""
    credential_master_key: str = ""
    database_url: str = ""
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:5000"
    cors_origins: list[str] = field(default_factory=list)
    cookie_secure: bool = False
    cookie_samesite: str = "Lax"
    session_cookie_name: str = "mc_session"
    session_ttl_hours: int = 24
    admin_emails: list[str] = field(default_factory=list)
    dev_auth_enabled: bool = False
    demo_mode_enabled: bool = True
    # Public read-only demo workspace. Enabled by default so visitors can
    # explore without any OAuth credentials or owner configuration.
    showcase_mode_enabled: bool = True
    # Self-service email/password authentication (always available; no owner
    # OAuth setup required).
    password_auth_enabled: bool = True
    registration_enabled: bool = True
    password_min_length: int = 10
    email_verify_ttl_hours: int = 48
    password_reset_ttl_minutes: int = 30
    # Optional email delivery for verification and password-reset links.
    # When not configured, the API/UI clearly report that email is unavailable.
    email_from: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    resend_api_key: str = ""
    # In-app telemetry persistence and retention (uses the existing database).
    metrics_persistence_enabled: bool = True
    metrics_flush_interval_seconds: int = 15
    metrics_retention_days: int = 8
    analytics_retention_days: int = 365
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = ""
    aws_allowed_regions: list[str] = field(
        default_factory=lambda: ["ap-south-1", "us-east-1", "us-west-2", "eu-central-1"]
    )
    aws_verified_account_ids: list[str] = field(default_factory=list)
    gcp_verified_project_ids: list[str] = field(default_factory=list)
    provider_connect_timeout: int = 5
    provider_read_timeout: int = 12
    database_pool_size: int = 3
    database_max_overflow: int = 2
    trust_proxy: bool = True
    log_level: str = "INFO"
    frontend_dist_dir: str = ""
    auto_create_schema: bool = False
    rate_limit_enabled: bool = True
    # Observability (all optional; integrations are no-ops when unset).
    release: str = "unknown"
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.0
    log_drain_url: str = ""
    log_drain_token: str = ""
    # MultiCloudApp Intelligence agent configuration. The local deterministic
    # knowledge/FAQ/reasoning engine is always available; an optional
    # OpenAI-compatible LLM endpoint is off unless explicitly configured.
    agent_enabled: bool = True
    agent_llm_enabled: bool = False
    agent_llm_provider: str = "openai_compatible"
    agent_llm_base_url: str = ""
    agent_llm_api_key: str = ""
    agent_llm_model: str = ""
    agent_llm_timeout_seconds: int = 20
    # Local-development-only allowlisted documentation workflow. Never active
    # in production; additionally requires explicit approval and CSRF.
    agent_code_execution_enabled: bool = False
    agent_workspace_repo_root: str = ""

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @classmethod
    def from_env(cls) -> Settings:
        env = os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "development"
        testing = os.getenv("TESTING", "").lower() in {"1", "true", "yes"} or env == "testing"
        cors = _csv("CORS_ORIGINS")
        backend_url = (
            os.getenv("BACKEND_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:5000"
        ).rstrip("/")
        # Single-origin deployments serve the SPA from this backend, so default the
        # frontend URL to the backend URL unless FRONTEND_URL is explicitly given.
        frontend = (os.getenv("FRONTEND_URL") or backend_url).rstrip("/")
        if not cors:
            cors = [frontend]
        settings = cls(
            environment=env,
            testing=testing,
            secret_key=os.getenv("FLASK_SECRET_KEY", ""),
            credential_master_key=os.getenv("CREDENTIAL_MASTER_KEY", ""),
            database_url=_normalize_database_url(os.getenv("DATABASE_URL", "")),
            frontend_url=frontend,
            backend_url=backend_url,
            cors_origins=cors,
            cookie_secure=_env_bool("COOKIE_SECURE", env.lower() == "production"),
            cookie_samesite=os.getenv("COOKIE_SAMESITE", "None" if env.lower() == "production" else "Lax"),
            session_cookie_name=os.getenv("SESSION_COOKIE_NAME", "mc_session"),
            session_ttl_hours=_env_int("SESSION_TTL_HOURS", 24),
            admin_emails=[e.lower() for e in _csv("ADMIN_EMAILS")],
            dev_auth_enabled=_env_bool("DEV_AUTH_ENABLED", False),
            demo_mode_enabled=_env_bool("DEMO_MODE_ENABLED", True),
            showcase_mode_enabled=_env_bool(
                "SHOWCASE_MODE_ENABLED", _env_bool("PUBLIC_DEMO_ENABLED", True)
            ),
            password_auth_enabled=_env_bool("PASSWORD_AUTH_ENABLED", True),
            registration_enabled=_env_bool("REGISTRATION_ENABLED", True),
            password_min_length=max(8, min(_env_int("PASSWORD_MIN_LENGTH", 10), 128)),
            email_verify_ttl_hours=max(1, min(_env_int("EMAIL_VERIFY_TTL_HOURS", 48), 168)),
            password_reset_ttl_minutes=max(5, min(_env_int("PASSWORD_RESET_TTL_MINUTES", 30), 120)),
            email_from=(os.getenv("EMAIL_FROM") or os.getenv("SMTP_FROM") or "").strip()[:320],
            smtp_host=(os.getenv("SMTP_HOST") or "").strip()[:255],
            smtp_port=max(1, min(_env_int("SMTP_PORT", 587), 65535)),
            smtp_username=(os.getenv("SMTP_USERNAME") or "").strip()[:320],
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            smtp_starttls=_env_bool("SMTP_STARTTLS", True),
            smtp_ssl=_env_bool("SMTP_SSL", False),
            resend_api_key=(os.getenv("RESEND_API_KEY") or "").strip(),
            metrics_persistence_enabled=_env_bool("METRICS_PERSISTENCE_ENABLED", True),
            metrics_flush_interval_seconds=max(5, min(_env_int("METRICS_FLUSH_INTERVAL_SECONDS", 15), 300)),
            metrics_retention_days=max(1, min(_env_int("METRICS_RETENTION_DAYS", 8), 90)),
            analytics_retention_days=max(1, min(_env_int("PRODUCT_ANALYTICS_RETENTION_DAYS", 365), 730)),
            google_client_id=os.getenv("GOOGLE_CLIENT_ID", ""),
            google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET", ""),
            google_redirect_uri=os.getenv("GOOGLE_REDIRECT_URI", ""),
            github_client_id=os.getenv("GITHUB_CLIENT_ID", ""),
            github_client_secret=os.getenv("GITHUB_CLIENT_SECRET", ""),
            github_redirect_uri=os.getenv("GITHUB_REDIRECT_URI", ""),
            aws_allowed_regions=_csv(
                "AWS_ALLOWED_REGIONS", "ap-south-1,us-east-1,us-west-2,eu-central-1"
            ),
            aws_verified_account_ids=_csv("AWS_VERIFIED_ACCOUNT_IDS"),
            gcp_verified_project_ids=_csv("GCP_VERIFIED_PROJECT_IDS"),
            provider_connect_timeout=_env_int("PROVIDER_CONNECT_TIMEOUT", 5),
            provider_read_timeout=_env_int("PROVIDER_READ_TIMEOUT", 12),
            database_pool_size=_env_int("DATABASE_POOL_SIZE", 3),
            database_max_overflow=_env_int("DATABASE_MAX_OVERFLOW", 2),
            trust_proxy=_env_bool("TRUST_PROXY", True),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            frontend_dist_dir=os.getenv("FRONTEND_DIST_DIR", ""),
            auto_create_schema=_env_bool("AUTO_CREATE_SCHEMA", env.lower() != "production"),
            rate_limit_enabled=_env_bool("RATE_LIMIT_ENABLED", True),
            release=(
                os.getenv("APP_RELEASE") or os.getenv("RENDER_GIT_COMMIT") or "unknown"
            ).strip()[:80],
            sentry_dsn=os.getenv("SENTRY_DSN", "").strip(),
            sentry_traces_sample_rate=_env_float("SENTRY_TRACES_SAMPLE_RATE", 0.0),
            log_drain_url=os.getenv("LOG_DRAIN_URL", "").strip(),
            log_drain_token=os.getenv("LOG_DRAIN_TOKEN", "").strip(),
            agent_enabled=_env_bool("AGENT_ENABLED", True),
            agent_llm_enabled=_env_bool("AGENT_LLM_ENABLED", False),
            agent_llm_provider=(os.getenv("AGENT_LLM_PROVIDER") or "openai_compatible").strip().lower()[:40],
            agent_llm_base_url=(os.getenv("AGENT_LLM_BASE_URL") or "").strip()[:500],
            agent_llm_api_key=(os.getenv("AGENT_LLM_API_KEY") or "").strip()[:500],
            agent_llm_model=(os.getenv("AGENT_LLM_MODEL") or "").strip()[:120],
            agent_llm_timeout_seconds=max(2, min(_env_int("AGENT_LLM_TIMEOUT_SECONDS", 20), 60)),
            agent_code_execution_enabled=_env_bool("AGENT_CODE_EXECUTION_ENABLED", False),
            agent_workspace_repo_root=(os.getenv("AGENT_WORKSPACE_REPO_ROOT") or "").strip()[:500],
        )
        if not settings.frontend_dist_dir:
            settings.frontend_dist_dir = os.path.abspath(
                os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
            )
        if settings.is_production and settings.dev_auth_enabled:
            raise RuntimeError("DEV_AUTH_ENABLED must not be enabled in production")
        if settings.cookie_samesite == "None" and not settings.cookie_secure:
            raise RuntimeError("COOKIE_SAMESITE=None requires COOKIE_SECURE=true")
        if settings.cookie_samesite not in {"Lax", "Strict", "None"}:
            raise RuntimeError("COOKIE_SAMESITE must be Lax, Strict or None")
        if not settings.database_url:
            if settings.testing:
                settings.database_url = "sqlite+pysqlite:///:memory:"
            elif settings.is_production:
                raise RuntimeError("DATABASE_URL is required in production")
            else:
                settings.database_url = "sqlite+pysqlite:///./dev.db"
        if not settings.secret_key:
            if settings.testing:
                settings.secret_key = "test-secret-key-not-for-production"
            else:
                raise RuntimeError("FLASK_SECRET_KEY is required")
        if not settings.credential_master_key:
            if settings.testing:
                settings.credential_master_key = base64.b64encode(b"0" * 32).decode()
            else:
                raise RuntimeError("CREDENTIAL_MASTER_KEY is required")
        return settings

    def validate_master_key(self) -> bytes:
        try:
            raw = base64.b64decode(self.credential_master_key, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("CREDENTIAL_MASTER_KEY must be base64-encoded 32 bytes") from exc
        if len(raw) != 32:
            raise RuntimeError("CREDENTIAL_MASTER_KEY must decode to exactly 32 bytes")
        return raw

    def oauth_redirect_uri(self, provider: str) -> str:
        if provider == "google":
            return self.google_redirect_uri or f"{self.backend_url}/api/auth/google/callback"
        if provider == "github":
            return self.github_redirect_uri or f"{self.backend_url}/api/auth/github/callback"
        raise ValueError(f"Unknown OAuth provider: {provider}")
