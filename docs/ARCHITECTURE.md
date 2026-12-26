# Architecture

## Overview

MultiCloud Control Center is a single-origin web application:

```text
Browser (React 19 + Vite SPA)
        │  HTTPS, same-origin cookies, X-CSRF-Token
        ▼
Flask application (Gunicorn, 1 worker × threads by default on Render free plan)
  ├── /api/auth/*         OAuth, dev login, session, profile
  ├── /api/credentials    AES-256-GCM credential vault
  ├── /api/providers/*    eligibility, regions, machine types, images
  ├── /api/instances/*    inventory, policy plan, confirm, lifecycle, demo
  ├── /api/meta, /api/dashboard, /api/audit-logs, /api/operations
  ├── /api/executive/overview  tenant-scoped Executive Command Center metrics
  ├── /health, /ready, /api/ready, /api/health  liveness/readiness probes
  └── /*                  SPA static files from FRONTEND_DIST_DIR (backend/static)
        │
        ├── Policy engine (pure, deterministic, versioned catalog)
        ├── Provider adapters (AWS, GCP, OCI SDKs)
        └── PostgreSQL (SQLAlchemy 2 + Alembic)
```

In production the root `Dockerfile` builds the frontend with Node and copies `frontend/dist` to `/app/static`; Flask serves it via `_register_spa_routes`. Same-origin serving avoids cross-site cookie/CORS complications. The API-only `backend/Dockerfile` is included for separate backend deployments but is not used by Render.

## Backend layout

| Module | Responsibility |
| --- | --- |
| `app/__init__.py` | App factory, blueprint registration, error handlers, security/CORS headers, request logging, SPA serving. |
| `app/config.py` | `Settings.from_env()` — environment-only configuration, production guards (required secrets, `DEV_AUTH_ENABLED` forbidden, `SameSite=None` requires secure cookies). |
| `app/db.py` | SQLAlchemy engine/session factory; `postgres://` URL normalisation; SQLite `StaticPool` support in tests. |
| `app/models.py` | ORM models: `User`, `UserSession`, `OAuthState`, `ProviderCredential`, `InstanceCache`, `CreatePlan`, `Operation`, `AuditLog`, `RateLimitEvent`. |
| `app/security/crypto.py` | `CredentialCipher` using AES-256-GCM; AAD binds ciphertext to `(user_id, provider)`. |
| `app/security/tokens.py` | Random token generation, SHA-256 token hashing, constant-time comparison. |
| `app/security/ratelimit.py` | Database-backed fixed-window rate limiting for auth and sensitive endpoints. |
| `app/auth/oauth.py`, `service.py`, `routes.py` | Google OAuth (PKCE + state), GitHub OAuth (state), random hashed server-side session tokens in HTTP-only cookies, CSRF enforcement for mutating methods, dev login only outside production. |
| `app/policies/catalog.py` | Versioned allowlist constants + public `catalog_snapshot()`. Current `CATALOG_VERSION = "2026-12-26.1"`. |
| `app/policies/engine.py` | `evaluate_create(...)` and lifecycle allow checks; produces `PolicyDecision` with per-check results, warnings and normalized spec. |
| `app/providers/base.py` | Dataclasses and the abstract provider contract. |
| `app/providers/aws.py`, `gcp.py`, `oci.py` | Provider adapters, error mapping, response sanitisation. |
| `app/providers/util.py` | Shared helpers (policy-state checks, metadata allowlisting). |
| `app/services/credentials.py` | Credential field allowlists, validation workflow, encrypted storage, public metadata projection. |
| `app/services/provisioning.py` | Plan creation, confirmation token hashing/expiry, idempotent confirm, lifecycle action workflow, operation recording. |
| `app/services/audit.py` | `AuditLogger`, `record_audit`, `scrub`, operation/credential serialisers. |
| `app/routes/*.py` | JSON blueprints for credentials, providers, instances, meta/dashboard/audit, health probes and Executive overview. |
| `app/services/health.py` | Liveness payload and readiness evaluation (DB `SELECT 1` + required-table inspection). |
| `app/services/executive.py` | Tenant-scoped Executive Command Center aggregation with metric contract and explicit unavailable metrics. |
| `app/observability.py` | Bounded in-process metrics registry, optional Sentry init/capture and event scrubbing. |
| `app/logging_config.py` | JSON structured logging, redaction and optional buffered NDJSON log drain. |

## Provider adapter contract

`app/providers/base.py` defines `CloudProvider` with:

- `validate_credentials(credentials) -> CredentialValidationResult`
- `list_instances(credentials) -> list[Instance]`
- `create_instance(credentials, spec, policy_decision) -> InstanceOperation`
- `get_instance(credentials, instance_id) -> Instance`
- `start_instance`, `stop_instance`, `reboot_instance`, `terminate_instance`
- `list_regions(credentials) -> list[Region]`
- `list_machine_types(credentials, region) -> list[MachineType]`
- `list_images(credentials, region) -> list[ImageOption]`
- `get_account_eligibility(credentials, metadata) -> AccountEligibility`
- `get_account_usage(credentials) -> AccountUsage`

`create_instance` and lifecycle methods call `ensure_allowed(policy_decision)` and re-check local allowlists before invoking SDKs, so a bug or bypass in the route layer still cannot push an unapproved configuration to a provider. Demo records never enter adapters.

Provider identifiers returned in APIs are normalised (`accepted`, `PENDING`, `STARTING`, `RUNNING`, `STOPPING`, `STOPPED`, `REBOOTING`, `TERMINATING`, `TERMINATED`, `UNKNOWN`). Instances are stored in `InstanceCache` scoped by `(user_id, provider, external_id)`; demo rows use the same table with `is_demo = true` and an explicit `demo_label`.

## Provisioning flow (two-phase, idempotent)

1. The wizard calls discovery endpoints (`/eligibility`, `/regions`, `/machine-types`, `/images`). Each validates that the user has a connected, validated credential for that provider and enforces tenant isolation.
2. `POST /api/instances/plan` with `{provider, spec}`:
   - loads the user's credential, decrypts it in memory, fetches live account eligibility, usage and verifies the selected image with the provider (fail closed if verification fails);
   - calls `evaluate_create(...)`;
   - records an `AuditLog` entry for `instance.plan` with the decision (allowed or blocked);
   - for allowed plans, stores a `CreatePlan` row containing the normalized spec, policy snapshot hash, a hashed one-time confirmation token and an expiry (10 minutes), and returns the plaintext token once.
3. `POST /api/instances/confirm` with `{confirmation_token, idempotency_key?}`:
   - hashes the token, atomically claims (consumes) the one-time plan;
   - re-fetches eligibility/usage/image and re-evaluates policy at confirmation time;
   - if policy now blocks, records the blocked plan and returns a policy error — no provider call;
   - if allowed, calls `provider.create_instance` with the stored policy decision;
   - records an `Operation` row (`accepted` or `failed`), refreshes instance cache on success and writes audit logs; returns 201 with `{operation, instance, replayed}`.
   - `idempotency_key` within the plan prevents duplicate provider calls on client retries.

Lifecycle actions (`POST /api/instances/action`):

- `start` and `reboot` are allowed only when the instance's machine type is in the verified catalog and its region is allowlisted (GCP region allowlist; OCI home region from tenancy subscriptions). This check happens server-side before the provider call.
- `stop` and `terminate` are always allowed; `terminate` requires `confirm: true` in the body.
- Demo rows are mutated locally without any provider call and responses include `demo: true`.
- Every action is recorded in `Operation` and `AuditLog`.

## Demo mode

`POST /api/instances/demo` inserts clearly labelled simulated rows for the requested (or all) providers; `DELETE /api/instances/demo` removes only the user's demo rows. Demo rows are shown with a `DEMO DATA` badge and are never passed to provider adapters. This is the only simulated behaviour in the application; live operations always report real provider results or failures.

## Database schema (Alembic `0001_initial`)

- `users` — identity, email (unique), name, avatar, admin flag, timestamps.
- `user_sessions` — hashed session token, CSRF token, expiry, revocation, IP/user-agent summary; FK to users.
- `oauth_states` — one-time OAuth state + optional PKCE verifier; expiry and used timestamp.
- `provider_credentials` — user, provider, label, AES-256-GCM ciphertext + nonce, status/message, sanitized metadata JSON, validation timestamp; unique `(user_id, provider)`.
- `instance_cache` — user, provider, external id, name, state, region, zone, machine type, architecture, IPs, disk type/size, `is_demo`, `demo_label`, provider metadata, sync timestamp; unique `(user_id, provider, external_id)`.
- `create_plans` — user, provider, normalized spec JSON, decision JSON, spec hash, hashed confirmation token, expiry, consumed/used timestamps, redacted credential reference.
- `operations` — user, provider, credential id, instance external id, action, status, provider request id, error code, message, idempotency key, request spec/result JSON, timestamps.
- `audit_logs` — user (nullable), action, outcome, provider, resource type/id, message, scrubbed details JSON, IP, timestamp; indexed for tenant/time queries.
- `rate_limit_events` — bucket key, window start, counter; unique key/window.

Migrations run at container start via `backend/scripts/start.sh` (`RUN_MIGRATIONS=true`). `AUTO_CREATE_SCHEMA` is used for tests/local development only and defaults to `false` in production.

## Frontend architecture

- `src/main.tsx` mounts `BrowserRouter` + `AuthProvider` + `App`.
- `src/auth.tsx` loads `/api/auth/me` on start, stores the CSRF token in memory, wires the global 401 handler and exposes `devLogin`, `logout`, OAuth URL helper.
- `src/api.ts` wraps `fetch` with `credentials: "include"`, JSON parsing, `X-CSRF-Token` on mutating methods and structured `ApiError`.
- Routes are protected by `ProtectedRoute`; unauthenticated access to `/app/*` redirects to `/login`.
- Pages: Landing (`/`), Login (`/login`), Dashboard (`/app`), Executive Command Center (`/app/executive`), Providers (`/app/providers`), Instances (`/app/instances`), Instance detail (`/app/instances/detail?provider=…&external_id=…`), Create wizard (`/app/create`, 10 steps), Free-tier policy (`/app/policy`), Audit logs (`/app/audit`), Profile/settings (`/app/settings`), Help (`/app/help`).
- `src/components/ErrorBoundary.tsx` wraps the app and renders a recoverable fallback for unexpected render errors.
- `src/components/Layout.tsx` provides the accessible sidebar (skip link, mobile menu/scrim, Escape close, `aria-expanded`).

The 10-step wizard order: Provider → Eligibility → Instance name → Region → Zone/AD → Machine type → Image → Storage → Networking (public IP is blocked by policy) → Review & confirm. Every spec change invalidates any existing plan/confirmation. The UI never fabricates provider success and renders failures from API responses.

## Error handling and observability

- Domain errors derive from `AppError` (`UnauthorizedError`, `ForbiddenError`, `NotFoundError`, `ValidationError`, `CredentialError`, `PolicyViolationError`, `ProviderError`, `RateLimitError`, …) and serialise to `{"error": {"code", "message", "details?"}}`.
- Unexpected exceptions return a generic 500 with a request id; details are logged server-side without secrets.
- Request logs are JSON with method, path, status, duration and request id; probe routes (`/health`, `/ready`, `/api/health`, `/api/ready`) are excluded. Sensitive keys are redacted. Provider failures are mapped to safe codes/messages.
- Request/correlation IDs: incoming `X-Request-Id` / `X-Correlation-Id` are reused (sanitised) or generated; both are returned on responses.
- Liveness (`/health`) never touches the database or optional integrations. Readiness (`/ready`, `/api/ready`, `/api/health`) checks DB connectivity and required tables and returns `503` when not ready.
- Optional Sentry (`SENTRY_DSN`) uses `send_default_pii=False` and a scrubbing `before_send`; optional log drain (`LOG_DRAIN_URL` + `LOG_DRAIN_TOKEN`) ships redacted NDJSON asynchronously and drops on failure. Both are no-ops when unset.
- Executive metrics come from tenant-scoped persisted data, server configuration or the in-process metrics registry; external billing/incident/time-saving metrics are returned as `data_basis: "unavailable"` with `value: null`.
- Security headers on every response: CSP, HSTS (secure cookies), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, COOP. `ProxyFix` honours one proxy hop (Render) for scheme/client IP.

## Deployment topology

- **Render**: one free Docker web service (`render.yaml`) with health check `/api/health` (readiness); external PostgreSQL (Supabase) via `DATABASE_URL`; all secrets `sync: false`; optional monitoring variables are `sync: false` and disabled when unset.
- **Docker Compose (local)**: app container + Postgres 16 container, development auth enabled, throwaway secrets.
- No Terraform, Kubernetes manifests, EC2 provisioning scripts or paid resources are referenced by the app, Dockerfile, Compose file, CI or Render blueprint.
