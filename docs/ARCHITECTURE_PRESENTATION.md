# ARCHITECTURE_PRESENTATION.md — Architecture & Technology Choices

Source of truth: `docs/ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `render.yaml`, `Dockerfile`.

## High-level architecture (verified)

```text
Users / Cloud Engineers
        │ HTTPS · same-origin HTTP-only session cookie + X-CSRF-Token
        ▼
React 19 + Vite 7 + TypeScript SPA (built into /app/static)
        │ /api/* JSON
        ▼
Flask 3 API (Gunicorn, 1 worker × threads on Render free)
   ├── /api/auth/*          Google/GitHub OAuth, sessions, CSRF, rate limit
   ├── /api/credentials     AES-256-GCM credential vault
   ├── /api/providers/*     eligibility, regions, machine types, images
   ├── /api/instances/*     inventory, plan, confirm, lifecycle, demo
   ├── /api/meta, /api/dashboard, /api/audit-logs, /api/operations
   ├── /api/executive/overview  sourced tenant-scoped metrics
   ├── /health, /ready, /api/ready, /api/health  probes
   ├── Policy engine        catalog 2026-12-26.1, fail-closed
   ├── Provider adapters    boto3 (AWS) · google-cloud-compute (GCP) · oci (OCI)
   └── SQLAlchemy 2 + Alembic ──► Supabase PostgreSQL (DATABASE_URL)
        │
        └──► AWS / GCP / OCI APIs (only after approved plan + explicit confirmation)
```

Side channels: JSON structured logging with redaction, request/correlation IDs, bounded in-process metrics registry, optional Sentry (`SENTRY_DSN`) and optional NDJSON log drain (both no-ops when unset).

Deployment surround: GitHub → GitHub Actions CI → root multi-stage Dockerfile → Render free web service with `/api/health` health check.

## Request flow (9 steps)

1. User accesses the HTTPS service.
2. Flask serves the built React SPA at `/` and deep links (SPA fallback).
3. Authentication: configured Google (PKCE + state + verified email) or GitHub (state + verified email) OAuth; dev sign-in only outside production.
4. Frontend calls same-origin `/api/*` with cookies and `X-CSRF-Token` on mutations.
5. Backend validates session, tenant ownership, CSRF/Origin and DB-backed rate limits.
6. Business logic runs: credential vault, policy engine, two-phase plan/confirm service.
7. SQLAlchemy 2 persists sessions, plans, operations, cache and audit records in PostgreSQL.
8. Provider adapters call external SDKs only when a policy decision allows and the user confirmed; demo rows never enter adapters.
9. Sanitised JSON returns real provider outcomes, blocked decisions or explicit errors with request IDs.

## Database design

PostgreSQL was chosen for ACID guarantees on two-phase plans, one-time confirmation tokens and idempotent operations. Supabase provides managed PostgreSQL hosting and a TLS session pooler; **Supabase Auth is not used**. Render free has an ephemeral filesystem, so SQLite is limited to tests/local development.

Alembic `0001_initial` tables: `users`, `user_sessions`, `oauth_states`, `provider_credentials`, `instance_cache`, `create_plans`, `operations`, `audit_logs`, `rate_limit_events`. Migrations run at container start (`RUN_MIGRATIONS=true`); `AUTO_CREATE_SCHEMA=false` in production. Every tenant-scoped query checks `user_id` ownership.

## Security architecture

- Sessions: random 256-bit cookie token, SHA-256 hash stored in `user_sessions`; revocable server-side.
- CSRF: per-session token returned by `/api/auth/me` and sent in `X-CSRF-Token`; Origin validation on mutations.
- Credential vault: AES-256-GCM with AAD `(user_id, provider)`, env-only 32-byte master key, provider validation before storage, strict field allowlists, no plaintext return/logging.
- Policy: exact versioned allowlists, eligibility checks, public IP blocked, unknown/unverifiable fail closed, no auto-upgrades or paid fallbacks, adapter re-check before SDK calls.
- Audit: scrubbed detail JSON for plans, confirmations, blocked requests, credential events and provider operations.
- Headers: CSP, HSTS (secure cookies), `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, COOP; `ProxyFix` one hop.

## Technology rationale & trade-offs

| Choice | Why | Advantages | Limitations / cost |
| --- | --- | --- | --- |
| React 19 + Vite 7 + TS | Component UI, typed API | Small bundle, plain CSS design system, Vitest + RTL | SPA fallback needed; no SSR; bundled into image |
| Flask 3 + Gunicorn | Python cloud SDK ecosystem | Explicit API, Pydantic, SQLAlchemy 2 | One free-tier worker with threads; cold starts |
| PostgreSQL + Supabase | Persistent relational data | ACID, TLS pooler, Alembic | External DB config; free quotas; no secrets in repo |
| Docker | Repeatable single-origin image | SPA + API from one container, healthcheck | Local build unverified (no Docker CLI); CI builds |
| Render | Simple free HTTPS hosting | Blueprint, `/api/health`, env secrets | 512 MB, sleep/cold start, ephemeral disk |
| GitHub Actions | Automated verification | pytest, ruff, Vitest, E2E, Docker, audits | CI pass is separate from Render auto-deploy |

## Honest boundaries

- Demo mode inserts labelled `DEMO DATA - not a real cloud resource` rows in the user's tenant and never calls providers.
- Executive metrics originate only from persisted tenant data, server configuration or the in-process registry; external billing/incident/time-saving metrics are `UNAVAILABLE`.
- Live provider flows and live production login depend on operator configuration and are not assumed working.
