"""MultiCloudApp Intelligence capability registry.

The registry is the single verified source of truth for *what exists, what is
missing, what is configured and how it is tested*. Answers from the agent are
derived from these definitions plus live runtime probes; they are never
hard-coded per question.

Every entry exposes the fields required by the product contract:

- capability name and description
- implementation status (implemented / partial / missing)
- relevant source files
- configuration status (from current server settings, computed at request time)
- dependencies
- test evidence
- operational status
- security implications
- cost implications
- last verification date
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from .llm import provider_status as llm_provider_status

LAST_VERIFIED = "2026-12-27"


@dataclass(frozen=True)
class Capability:
    id: str
    name: str
    category: str
    description: str
    status: str  # implemented | partial | missing
    source_files: tuple[str, ...]
    config_keys: tuple[str, ...]
    dependencies: tuple[str, ...]
    test_files: tuple[str, ...]
    security_implications: str
    cost_implications: str
    limitations: str
    notes: str = ""
    last_verified: str = LAST_VERIFIED

    def __post_init__(self) -> None:
        # A few definitions were authored with a bare string where a tuple is
        # expected (for example dependencies="None installed. ..."). Coerce those
        # fields defensively so list(...) never splits a sentence into characters.
        for field_name in ("source_files", "config_keys", "dependencies", "test_files"):
            value = getattr(self, field_name)
            if isinstance(value, str):
                cleaned = value.strip()
                object.__setattr__(self, field_name, (cleaned,) if cleaned else ())
            elif value is None:
                object.__setattr__(self, field_name, ())

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "implementation_status": self.status,
            "source_files": list(self.source_files),
            "config_keys": list(self.config_keys),
            "dependencies": list(self.dependencies),
            "test_files": list(self.test_files),
            "security_implications": self.security_implications,
            "cost_implications": self.cost_implications,
            "limitations": self.limitations,
            "notes": self.notes,
            "last_verification_date": self.last_verified,
        }


CAPABILITIES: tuple[Capability, ...] = (
    # ---------------------------------------------------------------- Auth & security
    Capability(
        id="google-oauth-signin",
        name="Google OAuth sign-in",
        category="authentication",
        description=(
            "Authorization-code OAuth 2.0 with PKCE and one-time state for Google sign-in; "
            "creates or links a user by verified email."
        ),
        status="implemented",
        source_files=(
            "backend/app/auth/oauth.py",
            "backend/app/auth/routes.py",
            "backend/app/auth/service.py",
            "backend/app/models.py",
        ),
        config_keys=("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"),
        dependencies=("Python standard library (urllib, hmac, hashlib)", "Flask"),
        test_files=("backend/tests/test_auth.py",),
        security_implications=(
            "Uses PKCE, hashed one-time OAuth state, HTTP-only session cookie and verified-email "
            "linking. Client secret is read from the environment and never stored in the database."
        ),
        cost_implications="No charge for creating or using OAuth sign-in; no paid API is called.",
        limitations="Requires operator-created OAuth credentials; not configured in this environment.",
    ),
    Capability(
        id="github-oauth-signin",
        name="GitHub OAuth sign-in",
        category="authentication",
        description="OAuth 2.0 sign-in with GitHub using one-time state and verified email lookup.",
        status="implemented",
        source_files=(
            "backend/app/auth/oauth.py",
            "backend/app/auth/routes.py",
            "backend/app/auth/service.py",
        ),
        config_keys=("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "GITHUB_REDIRECT_URI"),
        dependencies=("Python standard library (urllib)", "Flask"),
        test_files=("backend/tests/test_auth.py",),
        security_implications=(
            "One-time hashed state, no client secret in the browser or database, session token "
            "stored only as a SHA-256 hash server-side."
        ),
        cost_implications="GitHub OAuth App creation and sign-in are free.",
        limitations="Requires operator-created GitHub OAuth App credentials; not configured here.",
    ),
    Capability(
        id="dev-login",
        name="Development sign-in (non-production only)",
        category="authentication",
        description=(
            "Local email-based sign-in for development, tests and the Playwright E2E suite. "
            "Startup validation refuses DEV_AUTH_ENABLED=true in production."
        ),
        status="implemented",
        source_files=(
            "backend/app/auth/routes.py",
            "backend/app/auth/service.py",
            "backend/app/schemas.py",
            "backend/app/config.py",
        ),
        config_keys=("DEV_AUTH_ENABLED",),
        dependencies=("Flask",),
        test_files=("backend/tests/test_auth.py", "backend/tests/test_meta_static.py"),
        security_implications=(
            "Must never be enabled in production; configuration validation fails closed if it is. "
            "Rate-limited per IP."
        ),
        cost_implications="Free (local development only).",
        limitations="Disabled in production by design.",
    ),
    Capability(
        id="email-password-auth",
        name="Email/password registration, verification and reset",
        category="authentication",
        description=(
            "Self-service email/password accounts with scrypt password hashing, single-use hashed "
            "email-verification and password-reset tokens, session revocation on password change "
            "and optional SMTP delivery. Registration and reset endpoints are rate-limited and "
            "require an allowed Origin."
        ),
        status="implemented",
        source_files=(
            "backend/app/auth/passwords.py",
            "backend/app/auth/routes.py",
            "backend/app/auth/service.py",
            "backend/app/services/email.py",
            "backend/app/schemas.py",
            "backend/app/models.py",
            "frontend/src/pages/Register.tsx",
            "frontend/src/pages/ForgotPassword.tsx",
            "frontend/src/pages/ResetPassword.tsx",
            "frontend/src/pages/VerifyEmail.tsx",
        ),
        config_keys=(
            "PASSWORD_AUTH_ENABLED",
            "REGISTRATION_ENABLED",
            "EMAIL_FROM",
            "SMTP_HOST",
            "SMTP_PORT",
            "SMTP_USERNAME",
            "SMTP_PASSWORD",
        ),
        dependencies=("Flask", "SQLAlchemy", "Python hashlib.scrypt (stdlib)", "optional SMTP server"),
        test_files=("backend/tests/test_public_auth.py",),
        security_implications=(
            "Passwords and token values are stored only as scrypt/SHA-256 hashes; reset revokes "
            "existing sessions; responses never reveal whether an account exists; no secret is "
            "returned in API payloads."
        ),
        cost_implications=(
            "No paid service required. When SMTP is not configured, verification/reset links are "
            "reported as undeliverable rather than faked; no mail provider is bundled."
        ),
        limitations=(
            "Outbound email delivery is disabled unless the operator configures SMTP. Until then, "
            "verification/reset flows are functional in tests and expose explicit delivery-unconfigured "
            "status in production."
        ),
    ),
    Capability(
        id="sessions-csrf-ratelimit",
        name="Server-side sessions, CSRF protection and DB-backed rate limiting",
        category="security",
        description=(
            "Random 256-bit session tokens stored hashed server-side, HTTP-only cookies, per-session "
            "CSRF token required on mutating methods, origin checks and database-backed fixed-window "
            "rate limits."
        ),
        status="implemented",
        source_files=(
            "backend/app/auth/service.py",
            "backend/app/security/tokens.py",
            "backend/app/security/ratelimit.py",
            "backend/app/models.py",
        ),
        config_keys=("SESSION_TTL_HOURS", "SESSION_COOKIE_NAME", "COOKIE_SECURE", "COOKIE_SAMESITE", "RATE_LIMIT_ENABLED"),
        dependencies=("Flask", "SQLAlchemy"),
        test_files=("backend/tests/test_auth.py", "backend/tests/test_crypto.py"),
        security_implications=(
            "CSRF and origin enforced before any mutation; session cookies are HTTP-only and "
            "SameSite=None requires secure cookies; login/OAuth/showcase endpoints are rate-limited."
        ),
        cost_implications="Uses the existing database; no paid service.",
        limitations="Fixed-window rate limiting is stored in the application database (suitable for one service instance).",
    ),
    Capability(
        id="showcase-readonly-mode",
        name="Public read-only showcase workspace",
        category="demo",
        description=(
            "Optional shared guest tenant (SHOWCASE_MODE_ENABLED=true) seeded with three clearly "
            "labelled demo VM records. Every mutating request for the showcase user is rejected by "
            "the auth layer except signing out and stateless agent questions."
        ),
        status="implemented",
        source_files=(
            "backend/app/services/showcase.py",
            "backend/app/auth/routes.py",
            "backend/app/auth/service.py",
            "backend/app/agent/routes.py",
            "frontend/src/pages/Login.tsx",
            "frontend/src/components/Layout.tsx",
            "frontend/src/pages/Agent.tsx",
        ),
        config_keys=("SHOWCASE_MODE_ENABLED",),
        dependencies=("existing application stack",),
        test_files=("backend/tests/test_showcase.py", "backend/tests/test_agent_api.py"),
        security_implications=(
            "Shared non-admin tenant with no cloud credentials. Read-only enforcement is server-side "
            "in require_auth, not just hidden in the UI; demo rows are flagged is_demo=true."
        ),
        cost_implications="No additional service; uses the existing free web service and database.",
        limitations="No persistent per-visitor history, approvals or credential changes in showcase mode.",
    ),
    Capability(
        id="encrypted-credential-vault",
        name="AES-256-GCM encrypted credential vault",
        category="security",
        description=(
            "Cloud provider credentials are validated against the provider, encrypted with "
            "AES-256-GCM bound to user+provider (AAD), and never returned in plaintext or logged."
        ),
        status="implemented",
        source_files=(
            "backend/app/security/crypto.py",
            "backend/app/services/credentials.py",
            "backend/app/routes/credentials.py",
            "backend/app/models.py",
        ),
        config_keys=("CREDENTIAL_MASTER_KEY",),
        dependencies=("cryptography (AESGCM)", "boto3 / google-auth / oci for validation"),
        test_files=("backend/tests/test_crypto.py", "backend/tests/test_credentials.py"),
        security_implications=(
            "Master key is environment-only, exactly 32 bytes decoded; ciphertext is bound to the "
            "owning user and provider; metadata projection is allowlisted; secrets are scrubbed "
            "from audit details."
        ),
        cost_implications="No paid service. Uses the existing database row per provider per user.",
        limitations="Losing or rotating CREDENTIAL_MASTER_KEY makes stored credentials undecryptable.",
    ),
    # ---------------------------------------------------------------- Providers & policy
    Capability(
        id="aws-ec2-adapter",
        name="AWS EC2 provider adapter",
        category="cloud-provider",
        description="Implements the unified CloudProvider contract for AWS EC2 using boto3.",
        status="implemented",
        source_files=("backend/app/providers/aws.py", "backend/app/providers/base.py"),
        config_keys=("AWS_ALLOWED_REGIONS", "AWS_VERIFIED_ACCOUNT_IDS"),
        dependencies=("boto3",),
        test_files=("backend/tests/test_provider_aws.py", "backend/tests/test_provider_contract.py"),
        security_implications=(
            "Only allowlisted credential fields are accepted; provider errors are mapped to sanitised "
            "codes; policy allowlists are re-checked before mutating calls."
        ),
        cost_implications="Adapter code is free; any real AWS usage depends on account free-tier eligibility (not guaranteed).",
        limitations="Covered by mocked SDK tests; live AWS calls were not exercised in the verification environment.",
    ),
    Capability(
        id="gcp-compute-adapter",
        name="Google Compute Engine provider adapter",
        category="cloud-provider",
        description="Implements the unified CloudProvider contract for GCE using google-cloud-compute.",
        status="implemented",
        source_files=("backend/app/providers/gcp.py", "backend/app/providers/base.py"),
        config_keys=("GCP_VERIFIED_PROJECT_IDS",),
        dependencies=("google-cloud-compute", "google-auth"),
        test_files=("backend/tests/test_provider_gcp.py", "backend/tests/test_provider_contract.py"),
        security_implications="Service-account JSON is encrypted at rest; errors are sanitised; provider-level allowlist checks remain.",
        cost_implications="Adapter code is free; real GCP usage is account-specific and not guaranteed free.",
        limitations="Covered by mocked SDK tests; live GCP calls were not exercised in the verification environment.",
    ),
    Capability(
        id="oci-compute-adapter",
        name="Oracle Cloud Infrastructure Compute adapter",
        category="cloud-provider",
        description="Implements the unified CloudProvider contract for OCI Compute using the OCI Python SDK.",
        status="implemented",
        source_files=("backend/app/providers/oci.py", "backend/app/providers/base.py"),
        config_keys=("OCI home region from stored credential"),
        dependencies=("oci",),
        test_files=("backend/tests/test_provider_oci.py", "backend/tests/test_provider_contract.py"),
        security_implications="API signing key is encrypted at rest; tenancy/home-region checks are used for lifecycle guards.",
        cost_implications="Adapter code is free; Always Free quotas and eligibility were not re-verified in this snapshot.",
        limitations="Covered by mocked SDK tests; live OCI calls were not exercised in the verification environment.",
    ),
    Capability(
        id="free-tier-policy-engine",
        name="Central fail-closed free-tier policy engine",
        category="governance",
        description=(
            "Versioned allowlists for regions, machine types, images, disks and counts for AWS, GCP "
            "and OCI. Unknown or unverifiable configurations are blocked; auto-upgrade and paid "
            "fallbacks are never selected; public IP requests are flagged potentially chargeable."
        ),
        status="implemented",
        source_files=(
            "backend/app/policies/catalog.py",
            "backend/app/policies/engine.py",
            "backend/app/policies/__init__.py",
            "backend/app/routes/instances.py",
        ),
        config_keys=("AWS_ALLOWED_REGIONS", "AWS_VERIFIED_ACCOUNT_IDS", "GCP_VERIFIED_PROJECT_IDS"),
        dependencies=("Pydantic",),
        test_files=("backend/tests/test_policy.py", "backend/tests/test_provisioning.py"),
        security_implications="Policy evaluation is deterministic and server-side; provider adapters re-check allowlists before calls.",
        cost_implications="No paid service. Policy decisions match allowlists, not a guarantee that a cloud bill will be zero.",
        limitations="Catalog values are curated; third-party pricing/terms changes require updating the catalog version.",
    ),
    Capability(
        id="two-phase-provisioning",
        name="Two-phase confirmation-token provisioning",
        category="cloud-operations",
        description=(
            "POST /api/instances/plan evaluates policy and issues a short-lived hashed one-time token; "
            "POST /api/instances/confirm re-evaluates policy, consumes the token, honours an "
            "idempotency key and only then calls the provider."
        ),
        status="implemented",
        source_files=(
            "backend/app/services/provisioning.py",
            "backend/app/routes/instances.py",
            "backend/app/models.py",
        ),
        config_keys=(),
        dependencies=("SQLAlchemy", "provider adapters"),
        test_files=("backend/tests/test_provisioning.py", "backend/tests/test_instances.py"),
        security_implications="One-time token is stored hashed; replay is rejected; tenant isolation enforced on every query.",
        cost_implications="No paid service; provider calls occur only after explicit confirmation.",
        limitations="Live provider flows were not exercised in the verification environment (mocked/fake providers only).",
    ),
    Capability(
        id="guarded-lifecycle-actions",
        name="Guarded lifecycle actions (start/reboot/stop/terminate)",
        category="cloud-operations",
        description=(
            "Lifecycle API records every action as an Operation and AuditLog. Start/reboot require a "
            "verified free-tier catalog shape; terminate requires explicit confirm=true; demo rows "
            "are mutated locally with no provider call."
        ),
        status="implemented",
        source_files=("backend/app/services/provisioning.py", "backend/app/routes/instances.py"),
        config_keys=(),
        dependencies=("provider adapters",),
        test_files=("backend/tests/test_instances.py", "backend/tests/test_provisioning.py"),
        security_implications="Server-side allowlist checks occur before provider calls; audit entries are scrubbed.",
        cost_implications="No paid service; actions on real accounts follow provider free-tier policy.",
        limitations="Real provider lifecycle calls covered only by mocked tests.",
    ),
    Capability(
        id="demo-mode",
        name="Clearly labelled demo mode",
        category="demo",
        description=(
            "Seeds simulated inventory rows flagged is_demo=true with a visible DEMO DATA label. "
            "Demo rows never call provider APIs and are stored per tenant."
        ),
        status="implemented",
        source_files=(
            "backend/app/routes/instances.py",
            "backend/app/models.py",
            "frontend/src/pages/Instances.tsx",
            "frontend/src/pages/Dashboard.tsx",
        ),
        config_keys=("DEMO_MODE_ENABLED",),
        dependencies=("SQLAlchemy",),
        test_files=("backend/tests/test_instances.py",),
        security_implications="Demo records are tenant-scoped and never passed to provider adapters.",
        cost_implications="No cloud cost; demo rows are database rows only.",
        limitations="Simulated inventory only; it does not represent real cloud resources.",
    ),
    Capability(
        id="audit-trail",
        name="Tenant-scoped audit trail",
        category="governance",
        description=(
            "AuditLog records policy checks, confirmations, credential changes, provider operations, "
            "approvals and agent tool executions with secrets scrubbed."
        ),
        status="implemented",
        source_files=(
            "backend/app/services/audit.py",
            "backend/app/routes/meta.py",
            "backend/app/models.py",
            "frontend/src/pages/Audit.tsx",
        ),
        config_keys=(),
        dependencies=("SQLAlchemy",),
        test_files=("backend/tests/test_meta_static.py", "backend/tests/test_instances.py", "backend/tests/test_agent_api.py"),
        security_implications="Secret-like keys are removed by scrub(); audit entries are scoped to the owning user.",
        cost_implications="No paid service; rows accumulate in the existing database.",
        limitations="Audit log retention/rotation is not automated.",
    ),
    # ---------------------------------------------------------------- Visibility & ops
    Capability(
        id="executive-command-center",
        name="Executive Command Center",
        category="reporting",
        description=(
            "Seven-section executive view with a strict data-basis contract: every metric is labelled "
            "LIVE, DEMO or UNAVAILABLE with definition, source and timestamp. Metrics without a "
            "trustworthy source return value: null."
        ),
        status="implemented",
        source_files=(
            "backend/app/services/executive.py",
            "backend/app/routes/executive.py",
            "frontend/src/pages/Executive.tsx",
        ),
        config_keys=(),
        dependencies=("SQLAlchemy", "in-process metrics registry"),
        test_files=(
            "backend/tests/test_observability_executive.py",
            "frontend/src/test/executive.test.tsx",
        ),
        security_implications="Aggregates are tenant-scoped; invalid filters are rejected with 400.",
        cost_implications="No paid service; reads the existing database and process memory.",
        limitations=(
            "Cloud spend, estimated savings, manual hours saved, deployment timestamp and incident "
            "tracker are intentionally UNAVAILABLE until an external source is connected."
        ),
    ),
    Capability(
        id="health-readiness-probes",
        name="Liveness and readiness probes",
        category="operations",
        description=(
            "GET /health proves the process serves HTTP without touching dependencies. GET /ready, "
            "/api/ready and /api/health check database connectivity and required tables."
        ),
        status="implemented",
        source_files=(
            "backend/app/routes/health.py",
            "backend/app/services/health.py",
            "backend/app/__init__.py",
            "render.yaml",
        ),
        config_keys=(),
        dependencies=("SQLAlchemy",),
        test_files=("backend/tests/test_meta_static.py", "frontend/e2e/production.spec.ts"),
        security_implications="Probe payloads exclude connection strings, credentials and stack traces; excluded from request logs/metrics.",
        cost_implications="No paid service; used as the Render health check path /api/health.",
        limitations="Readiness requires the agent tables after migration 0002; deploying code before running migrations returns 503.",
    ),
    Capability(
        id="inprocess-request-metrics",
        name="In-process request metrics registry",
        category="observability",
        description=(
            "Bounded thread-safe registry of request counts, status classes, error rates, latency "
            "percentiles and per-route totals for the current process."
        ),
        status="implemented",
        source_files=("backend/app/observability.py", "backend/app/__init__.py"),
        config_keys=(),
        dependencies=("Python standard library",),
        test_files=("backend/tests/test_observability_executive.py",),
        security_implications="Never stores request bodies, headers, IP addresses or user identifiers; probe routes excluded.",
        cost_implications="Free; in-memory only.",
        limitations="Resets on restart/spin-down; not a historical time series; per-worker when GUNICORN_WORKERS > 1.",
    ),
    Capability(
        id="persisted-monitoring-and-incidents",
        name="Persisted monitoring telemetry, incident detection and overview",
        category="observability",
        description=(
            "Middleware records bounded per-route/per-minute request metrics in the database; the "
            "monitoring API aggregates a selected window, probes database latency, tracks auth event "
            "counts, deployment/process start events and deterministically detects 5xx spikes, latency "
            "regressions and unhandled exceptions with evidence and recovery verification."
        ),
        status="implemented",
        source_files=(
            "backend/app/services/monitoring.py",
            "backend/app/services/telemetry.py",
            "backend/app/routes/monitoring.py",
            "backend/app/__init__.py",
            "backend/migrations/versions/0003_public_product_platform.py",
            "frontend/src/pages/Monitoring.tsx",
        ),
        config_keys=(),
        dependencies=("Flask", "SQLAlchemy", "existing PostgreSQL/SQLite database"),
        test_files=(
            "backend/tests/test_monitoring.py",
            "frontend/src/test/intelligence.test.tsx",
        ),
        security_implications=(
            "Stores only aggregate counts/latency buckets and route templates, never request bodies, "
            "query strings, IPs or user identifiers. Monitoring endpoints require authentication "
            "(readable by the shared showcase tenant, read-only)."
        ),
        cost_implications="Free; uses the existing database and process memory, no external APM service.",
        limitations=(
            "No distributed tracing, external uptime probing, paging/alert transport or Render API "
            "integration is connected. Dashboard covers only this application instance and its "
            "persisted buckets (retention bounded)."
        ),
    ),
    Capability(
        id="optional-sentry-error-reporting",
        name="Optional Sentry error reporting",
        category="observability",
        description=(
            "When SENTRY_DSN is set, unexpected server errors are sent to Sentry with "
            "send_default_pii=False and a before_send scrubber removing bodies, cookies, sensitive "
            "headers and query strings."
        ),
        status="implemented",
        source_files=("backend/app/observability.py", "backend/app/config.py", "backend/requirements.txt"),
        config_keys=("SENTRY_DSN", "SENTRY_TRACES_SAMPLE_RATE", "APP_RELEASE"),
        dependencies=("sentry-sdk (optional; no-op when unset)", "sentry-sdk[flask] for FlaskIntegration"),
        test_files=("backend/tests/test_observability_executive.py",),
        security_implications="No-op when unset; PII disabled; scrubs credentials/cookies/headers before sending.",
        cost_implications="Free Developer plan exists with limits; paid Team plan is $29/month. Disabled by default; no paid subscription is required.",
        limitations=(
            "Optional integration only; SENTRY_DSN is not configured here. Tracing sample rate exists, "
            "but the app creates no custom spans (not distributed tracing)."
        ),
    ),
    Capability(
        id="optional-log-drain",
        name="Optional asynchronous log drain",
        category="observability",
        description=(
            "When LOG_DRAIN_URL and LOG_DRAIN_TOKEN are both set, redacted NDJSON log lines are shipped "
            "asynchronously in bounded batches; failures drop lines instead of blocking requests."
        ),
        status="implemented",
        source_files=("backend/app/logging_config.py", "backend/app/config.py"),
        config_keys=("LOG_DRAIN_URL", "LOG_DRAIN_TOKEN"),
        dependencies=("Python standard library",),
        test_files=("backend/tests/test_observability_executive.py",),
        security_implications="Formatter redacts secret-like fields before shipping; upload errors are never logged from inside the handler.",
        cost_implications="No paid service in this codebase; an external log service is operator-chosen (some have free tiers).",
        limitations="Disabled unless both variables are set; not configured here. Buffer drops lines under pressure.",
    ),
    Capability(
        id="distributed-tracing",
        name="Distributed tracing (OpenTelemetry spans + trace export)",
        category="observability",
        description=(
            "End-to-end request spans across the Flask app, database calls and provider adapters, "
            "exported to a tracing backend."
        ),
        status="missing",
        source_files=(
            "backend/app/observability.py",
            "backend/app/__init__.py",
            "backend/requirements.txt",
            "docs/MONITORING_GUIDE.md",
        ),
        config_keys=(),
        dependencies=(
            "None installed. OpenTelemetry Python SDK/exporter/Collector are not in backend/requirements.txt; "
            "no custom Sentry spans exist (only the optional SDK trace sample rate setting)."
        ),
        test_files=(),
        security_implications=(
            "When added, spans must use an allowlist of attributes and must never attach credentials, "
            "cookies, prompts, request bodies or user identifiers; exporter endpoints are operator-configured."
        ),
        cost_implications=(
            "OpenTelemetry SDK/Collector is open source (GENUINELY FREE). Free-tier backends exist "
            "(Sentry Developer, Grafana Cloud Free, Better Stack personal) with limits; paid plans only "
            "when higher volume/retention/users are required."
        ),
        limitations=(
            "Not implemented. Existing observability is limited to in-process metrics, optional Sentry "
            "error capture and an optional log drain."
        ),
    ),
    Capability(
        id="external-alerting-and-uptime",
        name="External uptime monitoring and alerting/paging",
        category="observability",
        description="External synthetic uptime checks and on-call alert routing/escalation.",
        status="missing",
        source_files=("docs/MONITORING_GUIDE.md", "render.yaml", "backend/app/services/health.py"),
        config_keys=(),
        dependencies=("None installed; no uptime or paging provider integration exists.",),
        test_files=(),
        security_implications="Any future alert webhook secrets must be environment-only and never logged.",
        cost_implications="Some uptime tools offer limited free plans; alerting/paging beyond free limits is paid.",
        limitations=(
            "Render restarts unhealthy instances via the /api/health health check, and Render Free "
            "services spin down after inactivity, but there is no external pager/alert integration."
        ),
    ),
    Capability(
        id="billing-and-cloud-spend-integration",
        name="Cloud billing / real spend integration",
        category="cost",
        description="Connect provider billing APIs to report real month-to-date cloud spend and savings.",
        status="missing",
        source_files=("backend/app/services/executive.py", "docs/MONITORING_GUIDE.md"),
        config_keys=(),
        dependencies=("No provider billing/Cost Explorer API integration is implemented.",),
        test_files=("backend/tests/test_observability_executive.py",),
        security_implications="Billing credentials would require least-privilege read-only access and encryption at rest.",
        cost_implications="Provider billing APIs themselves are generally free to call; cloud usage charges are separate.",
        limitations=(
            "The Executive Command Center reports cloud_spend_month_to_date, estimated_savings, "
            "manual_effort_saved_hours, deployment_timestamp and incident_tracker as UNAVAILABLE."
        ),
    ),
    Capability(
        id="high-availability-sla",
        name="Always-on high availability / multi-region SLA",
        category="infrastructure",
        description="Always-on multi-instance deployment with failover and an uptime SLA.",
        status="missing",
        source_files=("render.yaml", "Dockerfile", "docs/RENDER_DEPLOYMENT.md"),
        config_keys=(),
        dependencies=("Single free Render web service + external PostgreSQL.",),
        test_files=(),
        security_implications="No user data impact; availability limitation only.",
        cost_implications=(
            "Render Free web services spin down after 15 minutes without traffic and take about a "
            "minute to spin up; Supabase Free projects can pause on inactivity. An always-on SLA needs paid compute/plan."
        ),
        limitations="Single instance; no failover, no multi-region replication, no uptime guarantee.",
    ),
    # ---------------------------------------------------------------- AI Intelligence agent
    Capability(
        id="ai-intelligence-agent-core",
        name="AI Intelligence agent core (local deterministic engine)",
        category="ai-agent",
        description=(
            "Provider-independent copilot integrated into the Control Center. Routes questions across "
            "Knowledge, Operations, Engineering, Cost Intelligence and Interview Coach capabilities "
            "using a bundled generated repository knowledge snapshot, FAQ store, live probes and "
            "audited read-only tools. Works without any AI API subscription."
        ),
        status="implemented",
        source_files=(
            "backend/app/agent/service.py",
            "backend/app/agent/knowledge.py",
            "backend/app/agent/registry.py",
            "backend/app/agent/faq.py",
            "backend/app/agent/costs.py",
            "backend/app/agent/tools.py",
            "backend/app/agent/security.py",
            "backend/app/agent/routes.py",
            "backend/app/agent/data/knowledge_snapshot.json",
            "frontend/src/pages/Agent.tsx",
        ),
        config_keys=("AGENT_ENABLED",),
        dependencies=(
            "Flask, SQLAlchemy, Pydantic (existing); Python standard library only for retrieval; "
            "no AI SDK or paid API required.",
        ),
        test_files=("backend/tests/test_agent_api.py", "frontend/src/test/intelligence.test.tsx"),
        security_implications=(
            "Every endpoint requires an authenticated session; read-only bounded tools only for "
            "question answering; prompt-injection patterns are rejected; configured secret values and "
            "secret-like strings are redacted from answers, stored messages and audit details; "
            "retrieved text is treated as untrusted data, never instructions."
        ),
        cost_implications=(
            "Ã¢â€šÂ¹0 to run: deterministic local engine, no external calls by default. Optional hosted LLM "
            "is disabled by default and would be paid per token."
        ),
        limitations=(
            "Local engine answers from the bundled snapshot and live probes, not an open-ended LLM; "
            "responses are request/response JSON (no token streaming). Free-form off-topic questions "
            "may return is_grounded=false / unable_to_answer."
        ),
    ),
    Capability(
        id="agent-optional-llm-provider",
        name="Optional OpenAI-compatible LLM phrasing provider",
        category="ai-agent",
        description=(
            "Optional phrasing layer for low-confidence free-form questions, configured only through "
            "environment variables (AGENT_LLM_ENABLED=true + base URL + model; API key optional). "
            "Never required; any failure falls back to the local deterministic answer."
        ),
        status="implemented",
        source_files=("backend/app/agent/llm.py", "backend/app/config.py"),
        config_keys=(
            "AGENT_LLM_ENABLED",
            "AGENT_LLM_PROVIDER",
            "AGENT_LLM_BASE_URL",
            "AGENT_LLM_API_KEY",
            "AGENT_LLM_MODEL",
            "AGENT_LLM_TIMEOUT_SECONDS",
        ),
        dependencies=("Python standard library urllib (OpenAI-compatible /chat/completions JSON protocol)",),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications=(
            "No hardcoded keys or endpoints; API key only read from environment and never returned; "
            "retrieved evidence is sanitised inside <untrusted_evidence> blocks; responses are "
            "redacted/checked for secrets before display."
        ),
        cost_implications=(
            "Disabled by default. Hosted OpenAI-compatible APIs are PAID per token; local Ollama "
            "models are GENUINELY FREE but use your own hardware. The agent works fully without either."
        ),
        limitations="Not configured in this environment; not verified against a live external provider.",
    ),
    Capability(
        id="agent-approval-workflow",
        name="Agent approval workflow and audit trail",
        category="ai-agent",
        description=(
            "Workflow DISCOVER Ã¢â€ â€™ ANALYZE Ã¢â€ â€™ RESEARCH Ã¢â€ â€™ ESTIMATE COST Ã¢â€ â€™ PROPOSE Ã¢â€ â€™ APPROVE Ã¢â€ â€™ IMPLEMENT "
            "Ã¢â€ â€™ TEST Ã¢â€ â€™ REVIEW Ã¢â€ â€™ DEPLOY WITH APPROVAL. Approvals are tenant-scoped database records "
            "with pending/approved/rejected/blocked/executed/failed statuses, explicit decisions and audit logs."
        ),
        status="implemented",
        source_files=(
            "backend/app/agent/workflow.py",
            "backend/app/agent/routes.py",
            "backend/app/models.py",
            "backend/migrations/versions/0002_agent_intelligence.py",
            "frontend/src/pages/Agent.tsx",
        ),
        config_keys=(),
        dependencies=("SQLAlchemy", "existing audit service"),
        test_files=("backend/tests/test_agent_api.py", "frontend/src/test/intelligence.test.tsx"),
        security_implications=(
            "Execution requires status=approved plus confirm=true; CSRF and session required; "
            "showcase tenant cannot create/approve/execute approvals; every decision and execution "
            "attempt is recorded in audit_logs; deployment is never performed by the agent."
        ),
        cost_implications="Ã¢â€šÂ¹0; uses the existing database.",
        limitations="No automatic execution: a human must approve and trigger the isolated execution step.",
    ),
    Capability(
        id="agent-isolated-code-execution",
        name="Agent isolated implementation runner (local only, disabled by default)",
        category="ai-agent",
        description=(
            "Allowlisted local-only tool that, after approval, writes a generated artifact and test "
            "into an isolated per-approval workspace directory under AGENT_WORKSPACE_REPO_ROOT and "
            "runs a fixed pytest command there. It never edits the repository working tree, never "
            "commits/merges/pushes and never deploys."
        ),
        status="implemented",
        source_files=("backend/app/agent/tools.py", "backend/app/agent/workflow.py", "backend/app/agent/registry.py"),
        config_keys=("AGENT_CODE_EXECUTION_ENABLED", "AGENT_WORKSPACE_REPO_ROOT"),
        dependencies=("Python standard library subprocess (fixed argv, no shell)", "pytest executable from the running interpreter"),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications=(
            "Disabled by default and unconditionally blocked when APP_ENV=production. No arbitrary "
            "shell/SQL from model output: only fixed allowlisted operations, fixed argv, shell=False, "
            "timeout, minimal environment, path containment under the workspace root, isolated temp "
            "dir and no access to application secrets."
        ),
        cost_implications="Ã¢â€šÂ¹0; runs locally on existing compute only.",
        limitations="Cannot push, deploy, merge or call external APIs; in deployed Render environment it reports blocked/disabled honestly.",
    ),
    Capability(
        id="agent-cost-intelligence",
        name="Cost Intelligence agent",
        category="ai-agent",
        description=(
            "Classifies requested services/capabilities against a dated research snapshot as "
            "GENUINELY FREE / FREE WITH LIMITATIONS / PAID / TRIAL / PRICING UNVERIFIED, with quotas, "
            "limits, renewal/billing/overage/retention/cancellation/lock-in details, source links, "
            "INR estimates using a dated reference rate, and cheapest viable first ordering."
        ),
        status="implemented",
        source_files=(
            "backend/app/agent/costs.py",
            "backend/app/agent/data/cost_research.json",
            "backend/app/agent/routes.py",
        ),
        config_keys=(),
        dependencies=("Python standard library + Flask",),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications="Never purchases, signs up, upgrades or authorizes charges; exposes only public pricing research and no secrets.",
        cost_implications="All research is free; the agent may recommend paid options only with the reason they become necessary.",
        limitations=(
            "Pricing is a snapshot checked 2026-12-27; providers change terms. Unknown services are "
            "reported as PRICING UNVERIFIED rather than guessed."
        ),
    ),
    Capability(
        id="agent-capability-registry",
        name="Capability registry and matrix",
        category="ai-agent",
        description=(
            "Structured, generated registry of implemented/partial/missing capabilities with source "
            "files, configuration status, dependencies, test evidence, operational status, security, "
            "cost and last verification date. Updated when code/config changes by regenerating the snapshot."
        ),
        status="implemented",
        source_files=(
            "backend/app/agent/registry.py",
            "backend/app/agent/data/knowledge_snapshot.json",
            "backend/scripts/build_agent_knowledge.py",
        ),
        config_keys=(),
        dependencies=("Python standard library",),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications="Exposes only non-secret configuration status; secrets and values are never listed.",
        cost_implications="Ã¢â€šÂ¹0.",
        limitations="Source-file and test presence come from the generated snapshot; runtime configuration/operational status is probed live.",
    ),
    Capability(
        id="agent-interview-coach",
        name="Interview Coach agent",
        category="ai-agent",
        description=(
            "Prepares the user for CTO, principal engineer, director, SRE, cloud architect and hiring "
            "manager interviews with a grounded project walkthrough, persona-specific questions, "
            "trade-offs, demo script, honest strengths/limitations and roadmap."
        ),
        status="implemented",
        source_files=("backend/app/agent/service.py", "backend/app/agent/knowledge.py"),
        config_keys=(),
        dependencies=("bundled knowledge snapshot", "capability registry"),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications="Answers are grounded in repository evidence; no fabricated metrics, uptime or savings.",
        cost_implications="Ã¢â€šÂ¹0.",
        limitations="Coaching content is deterministic and based on the current repository snapshot.",
    ),
    Capability(
        id="agent-searchable-faq",
        name="Searchable FAQ knowledge centre",
        category="ai-agent",
        description=(
            "Searchable FAQ across getting started, architecture, stack, integrations, database, "
            "deployment, monitoring, security, troubleshooting, costs, limitations and roadmap, "
            "backed by the same verified snapshot as the chat agent, with follow-up questions."
        ),
        status="implemented",
        source_files=(
            "backend/app/agent/faq.py",
            "backend/app/agent/knowledge.py",
            "backend/app/agent/routes.py",
            "frontend/src/pages/Agent.tsx",
        ),
        config_keys=(),
        dependencies=("bundled knowledge snapshot",),
        test_files=("backend/tests/test_agent_api.py",),
        security_implications="Answers contain only vetted project facts and public sources; no secrets.",
        cost_implications="Ã¢â€šÂ¹0.",
        limitations="Entries are curated in the repository and regenerate with the knowledge snapshot.",
    ),
)

CAPABILITIES_BY_ID: dict[str, Capability] = {entry.id: entry for entry in CAPABILITIES}


def code_execution_status(settings: Any) -> dict[str, Any]:
    """Return the honest local-isolated-execution availability for this runtime."""

    environment = str(getattr(settings, "environment", "development") or "development").lower()
    enabled = bool(getattr(settings, "agent_code_execution_enabled", False))
    workspace_root = str(getattr(settings, "agent_workspace_repo_root", "") or "").strip()
    if environment == "production":
        return {
            "available": False,
            "reason": "production_forbidden",
            "detail": "Isolated code execution is unconditionally disabled in production.",
            "enabled_setting": enabled,
            "workspace_configured": bool(workspace_root),
        }
    if not enabled:
        return {
            "available": False,
            "reason": "code_execution_disabled",
            "detail": "AGENT_CODE_EXECUTION_ENABLED is false (default). Approval requests can still be proposed.",
            "enabled_setting": False,
            "workspace_configured": bool(workspace_root),
        }
    if not workspace_root:
        return {
            "available": False,
            "reason": "workspace_not_configured",
            "detail": "AGENT_WORKSPACE_REPO_ROOT is not configured.",
            "enabled_setting": True,
            "workspace_configured": False,
        }
    if not os.path.isdir(workspace_root):
        return {
            "available": False,
            "reason": "workspace_not_found",
            "detail": "AGENT_WORKSPACE_REPO_ROOT does not exist on this server.",
            "enabled_setting": True,
            "workspace_configured": True,
        }
    return {
        "available": True,
        "reason": "available",
        "detail": "Approved proposals can be implemented and tested in an isolated local directory only.",
        "enabled_setting": True,
        "workspace_configured": True,
    }


def _probe_configuration(
    capability_id: str,
    settings: Any,
    runtime: dict[str, Any],
) -> tuple[str, str, str]:
    """Return (configuration_status, configuration_detail, operational_status)."""

    sentry = runtime.get("sentry_status") or {}
    llm = runtime.get("llm_status") or llm_provider_status(settings)

    def oauth(prefix: str) -> tuple[str, str, str]:
        configured = bool(getattr(settings, f"{prefix}_client_id", "") and getattr(settings, f"{prefix}_client_secret", ""))
        if configured:
            return "configured", f"{prefix.upper()} OAuth client credentials are set in the environment.", "available"
        return "not_configured", f"Set {prefix.upper()}_CLIENT_ID and {prefix.upper()}_CLIENT_SECRET to enable.", "optional_unconfigured"

    if capability_id == "google-oauth-signin":
        return oauth("google")
    if capability_id == "github-oauth-signin":
        return oauth("github")
    if capability_id == "dev-login":
        if getattr(settings, "dev_auth_enabled", False):
            if str(getattr(settings, "environment", "")).lower() == "production":
                return "invalid", "DEV_AUTH_ENABLED is set in production (startup validation should reject this).", "unavailable"
            return "configured", "DEV_AUTH_ENABLED=true (non-production only).", "available"
        return "disabled", "DEV_AUTH_ENABLED=false.", "disabled"
    if capability_id == "showcase-readonly-mode":
        if getattr(settings, "showcase_mode_enabled", False):
            return "configured", "SHOWCASE_MODE_ENABLED=true; the read-only showcase workspace is available.", "available"
        return "disabled", "SHOWCASE_MODE_ENABLED=false; showcase sign-in returns 404.", "disabled"
    if capability_id == "demo-mode":
        if getattr(settings, "demo_mode_enabled", True):
            return "configured", "DEMO_MODE_ENABLED=true; labelled demo rows can be seeded.", "available"
        return "disabled", "DEMO_MODE_ENABLED=false.", "disabled"
    if capability_id == "optional-sentry-error-reporting":
        if sentry.get("configured"):
            return "configured", "Sentry SDK initialised from SENTRY_DSN.", "available"
        reason = str(sentry.get("reason") or "not_configured")
        return "not_configured", f"Sentry is disabled (reason: {reason}); the app works normally without it.", "optional_unconfigured"
    if capability_id == "optional-log-drain":
        configured = bool(getattr(settings, "log_drain_url", "") and getattr(settings, "log_drain_token", ""))
        if configured:
            return "configured", "LOG_DRAIN_URL and LOG_DRAIN_TOKEN are set.", "available"
        return "not_configured", "LOG_DRAIN_URL and/or LOG_DRAIN_TOKEN are not set; log drain is disabled.", "optional_unconfigured"
    if capability_id == "ai-intelligence-agent-core":
        if getattr(settings, "agent_enabled", True):
            return "configured", "AGENT_ENABLED=true; the deterministic local engine is active.", "available"
        return "disabled", "AGENT_ENABLED=false; agent endpoints report disabled.", "disabled"
    if capability_id == "agent-optional-llm-provider":
        if llm.get("configured"):
            return "configured", f"Optional provider enabled ({llm.get('provider')}, model {llm.get('model')}); failures still fall back locally.", "available"
        return "not_configured", f"Optional LLM disabled ({llm.get('reason')}); the local deterministic engine answers.", "optional_unconfigured"
    if capability_id == "agent-isolated-code-execution":
        code_exec = runtime.get("code_execution") or code_execution_status(settings)
        if code_exec.get("available"):
            return "configured", str(code_exec.get("detail")), "available_after_approval"
        if code_exec.get("enabled_setting"):
            return "misconfigured", str(code_exec.get("detail")), str(code_exec.get("reason"))
        return "disabled", str(code_exec.get("detail")), str(code_exec.get("reason"))
    if capability_id == "health-readiness-probes":
        return "not_required", "No configuration needed; /api/health is the Render blueprint health check.", "available"
    if capability_id == "encrypted-credential-vault":
        configured = bool(getattr(settings, "credential_master_key", ""))
        if configured:
            return "configured", "CREDENTIAL_MASTER_KEY is present (value never exposed).", "available"
        return "not_configured", "CREDENTIAL_MASTER_KEY is missing; startup validation requires it.", "unavailable"
    if capability_id == "dev-login" or capability_id == "sessions-csrf-ratelimit":
        return "not_required", "Uses built-in defaults; optional tuning via environment variables.", "available"
    if capability_id == "email-password-auth":
        if not getattr(settings, "password_auth_enabled", True):
            return "disabled", "PASSWORD_AUTH_ENABLED=false; password sign-in endpoints are disabled.", "disabled"
        smtp_host = getattr(settings, "smtp_host", "")
        if getattr(settings, "registration_enabled", True) and smtp_host:
            return "configured", "Password auth enabled; SMTP is configured for verification/reset delivery.", "available"
        if getattr(settings, "registration_enabled", True):
            return (
                "not_configured",
                "Password auth and registration are enabled, but SMTP is not configured; verification/reset links are not delivered by email.",
                "available_without_email_delivery",
            )
        return "configured", "Password sign-in enabled; self-service registration is disabled.", "available"
    if capability_id in {
        "two-phase-provisioning",
        "guarded-lifecycle-actions",
        "free-tier-policy-engine",
        "audit-trail",
        "executive-command-center",
        "inprocess-request-metrics",
        "persisted-monitoring-and-incidents",
        "agent-approval-workflow",
        "agent-cost-intelligence",
        "agent-capability-registry",
        "agent-interview-coach",
        "agent-searchable-faq",
    }:
        return "not_required", "No external configuration required; uses the existing application stack.", "available"
    if capability_id in {
        "aws-ec2-adapter",
        "gcp-compute-adapter",
        "oci-compute-adapter",
    }:
        return "not_required", "Adapter needs the user's own provider credential stored via the vault; no real account is connected in this environment.", "available_when_user_connects"
    if capability_id == "distributed-tracing":
        return "not_implemented", "No tracing SDK, instrumentation or exporter is configured because the capability is missing.", "not_implemented"
    if capability_id in {"external-alerting-and-uptime", "billing-and-cloud-spend-integration", "high-availability-sla"}:
        return "not_implemented", "No integration exists in this repository.", "not_implemented"
    return "not_required", "No extra configuration required.", "available" if _status_available(capability_id) else "unknown"


def _status_available(capability_id: str) -> bool:
    entry = CAPABILITIES_BY_ID.get(capability_id)
    return bool(entry and entry.status == "implemented")


def capability_matrix(
    settings: Any,
    *,
    runtime: dict[str, Any] | None = None,
    test_counts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Return the full registry with live configuration/operational status and test evidence."""

    runtime = runtime or {}
    counts = test_counts or {}
    rows: list[dict[str, Any]] = []
    for entry in CAPABILITIES:
        row = entry.as_dict()
        config_status, config_detail, operational = _probe_configuration(entry.id, settings, runtime)
        row["configuration_status"] = config_status
        row["configuration_detail"] = config_detail
        row["operational_status"] = operational
        evidence: list[str] = []
        for test_file in entry.test_files:
            if test_file in counts:
                evidence.append(f"{test_file} ({counts[test_file]} test definitions in repository)")
            else:
                evidence.append(test_file)
        row["test_evidence"] = evidence
        row["roadmap_status"] = _roadmap_status(entry, counts)
        rows.append(row)
    return rows


def capability_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"total": len(rows), "implemented": 0, "partial": 0, "missing": 0}
    for row in rows:
        status = row.get("implementation_status")
        if status in summary:
            summary[status] += 1
    return summary


# Adapters covered only by mocked tests with no live cloud account verification,
# and the isolated runner that is disabled by default and blocked in production.
_IMPLEMENTED_BUT_UNVERIFIED = {
    "aws-ec2-adapter",
    "gcp-compute-adapter",
    "oci-compute-adapter",
    "agent-isolated-code-execution",
    "agent-optional-llm-provider",
}

# Capabilities that cannot be delivered within the zero-cost single-instance
# constraint are explicitly blocked rather than planned as achievable now.
_BLOCKED_CAPABILITIES = {"high-availability-sla"}


def _roadmap_status(entry: Capability, counts: dict[str, int]) -> str:
    """Derive the required roadmap status vocabulary from repository evidence.

    The vocabulary is fixed: IMPLEMENTED AND VERIFIED, IMPLEMENTED BUT UNVERIFIED,
    PARTIALLY IMPLEMENTED, PLANNED, BLOCKED, UNAVAILABLE. A capability is only
    IMPLEMENTED AND VERIFIED when its implementation status is implemented and
    at least one referenced test file contains test definitions in the snapshot.
    """
    if entry.status == "missing":
        return "BLOCKED" if entry.id in _BLOCKED_CAPABILITIES else "PLANNED"
    if entry.status == "partial":
        return "PARTIALLY IMPLEMENTED"
    if entry.status != "implemented":
        return "UNAVAILABLE"
    has_test_definitions = any(int(counts.get(test_file, 0)) > 0 for test_file in entry.test_files)
    if entry.id in _IMPLEMENTED_BUT_UNVERIFIED or not has_test_definitions:
        return "IMPLEMENTED BUT UNVERIFIED"
    return "IMPLEMENTED AND VERIFIED"


def roadmap_summary(settings: Any, *, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    """Public, non-secret roadmap derived from the registry and bundled test snapshot."""
    from .knowledge import test_counts

    rows = capability_matrix(settings, runtime=runtime, test_counts=test_counts())
    phases = (
        {
            "phase": "Phase 1",
            "title": "AI interface and deterministic engine",
            "capability_ids": ("ai-intelligence-agent-core",),
            "detail": "Chat UI, grounded retrieval over the bundled repository snapshot and explicit fallback notice.",
        },
        {
            "phase": "Phase 2",
            "title": "Knowledge Agent",
            "capability_ids": ("ai-intelligence-agent-core", "agent-searchable-faq"),
            "detail": "Document-grounded answers with file citations, FAQ search and architecture explanations.",
        },
        {
            "phase": "Phase 3",
            "title": "Operations Agent",
            "capability_ids": ("persisted-monitoring-and-incidents", "inprocess-request-metrics", "health-readiness-probes"),
            "detail": "Read-only live probes, monitoring overview, incident detection and safe diagnostics.",
        },
        {
            "phase": "Phase 4",
            "title": "Engineering Agent",
            "capability_ids": ("agent-capability-registry", "agent-approval-workflow"),
            "detail": "Gap analysis and approval-gated proposals; no automatic push, merge or deployment.",
        },
        {
            "phase": "Phase 5",
            "title": "Cost Intelligence Agent",
            "capability_ids": ("agent-cost-intelligence",),
            "detail": "Dated pricing classifications with INR estimates and free-first recommendations.",
        },
        {
            "phase": "Phase 6",
            "title": "Interview Coach Agent",
            "capability_ids": ("agent-interview-coach",),
            "detail": "Grounded project narratives, trade-off explanations and demo preparation.",
        },
        {
            "phase": "Phase 7",
            "title": "Human-approved agentic workflows",
            "capability_ids": ("agent-approval-workflow", "agent-isolated-code-execution"),
            "detail": "Approval bound to user/tenant/action, audited decisions and an isolated runner disabled by default.",
        },
    )
    by_id = {row["id"]: row for row in rows}
    phase_rows = []
    for phase in phases:
        statuses = [by_id[cid]["roadmap_status"] for cid in phase["capability_ids"] if cid in by_id]
        if statuses and all(status == "IMPLEMENTED AND VERIFIED" for status in statuses):
            status = "IMPLEMENTED AND VERIFIED"
        elif any(status == "IMPLEMENTED AND VERIFIED" for status in statuses):
            status = "IMPLEMENTED BUT UNVERIFIED"
        elif any(status in {"IMPLEMENTED BUT UNVERIFIED", "PARTIALLY IMPLEMENTED"} for status in statuses):
            status = "PARTIALLY IMPLEMENTED"
        else:
            status = "PLANNED"
        phase_rows.append({**phase, "status": status, "capability_ids": list(phase["capability_ids"])})
    return {
        "verified_on": LAST_VERIFIED,
        "derived_from": "capability registry + bundled test snapshot counts",
        "status_vocabulary": [
            "IMPLEMENTED AND VERIFIED",
            "IMPLEMENTED BUT UNVERIFIED",
            "PARTIALLY IMPLEMENTED",
            "PLANNED",
            "BLOCKED",
            "UNAVAILABLE",
        ],
        "phases": phase_rows,
        "summary": capability_summary(rows),
        "status_counts": _status_counts(rows),
        "capabilities": [
            {
                "id": row["id"],
                "name": row["name"],
                "category": row["category"],
                "implementation_status": row["implementation_status"],
                "roadmap_status": row["roadmap_status"],
                "configuration_status": row["configuration_status"],
                "test_evidence": row["test_evidence"],
            }
            for row in rows
        ],
    }


def _status_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "IMPLEMENTED AND VERIFIED": 0,
        "IMPLEMENTED BUT UNVERIFIED": 0,
        "PARTIALLY IMPLEMENTED": 0,
        "PLANNED": 0,
        "BLOCKED": 0,
        "UNAVAILABLE": 0,
    }
    for row in rows:
        status = row.get("roadmap_status")
        if status in counts:
            counts[status] += 1
    return counts


def find_capabilities(rows: list[dict[str, Any]], query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Simple deterministic keyword matcher over registry entries (live rows)."""

    tokens = [t for t in _normalised_tokens(query) if len(t) > 2]
    if not tokens:
        return []
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        haystack = " ".join(
            [
                str(row.get("id") or ""),
                str(row.get("name") or ""),
                str(row.get("category") or ""),
                str(row.get("description") or ""),
                str(row.get("limitations") or ""),
            ]
        ).lower()
        hay_tokens = set(_normalised_tokens(haystack))
        score = sum(1.0 for token in tokens if token in hay_tokens)
        for token in tokens:
            if len(token) > 3 and token in haystack:
                score += 0.5
        if score >= 2.0:
            scored.append((score, row))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1]["id"])))
    return [row for _, row in scored[:limit]]


_STOP_WORDS = {
    "the", "this", "that", "with", "from", "what", "does", "have", "your", "about", "there",
    "which", "where", "when", "would", "could", "should", "into", "they", "them", "their", "and",
}


def _normalised_tokens(text: str) -> list[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in (text or ""))
    return [token for token in cleaned.split() if token not in _STOP_WORDS]
