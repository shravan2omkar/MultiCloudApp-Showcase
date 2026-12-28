# HOSTING_DECISIONS.md — Render, Supabase, GitHub and Docker

Verified configuration: `render.yaml`, `Dockerfile`, `backend/scripts/start.sh`, `.github/workflows/ci.yml`, `docker-compose.yml`.

## Deployment topology

```text
Developer ──► GitHub (public showcase repo)
                  │ push
                  ▼
            GitHub Actions CI
            pytest · ruff · typecheck · Vitest · build · Playwright E2E
            docker build · pip-audit · npm audit · gitleaks
                  │ (verification only)
                  ▼
            Root Dockerfile (Node 24 Vite build + Python 3.12 slim runtime)
                  │ image deployed by Render
                  ▼
            Render free web service (multicloud-control-center)
            start.sh: alembic upgrade head → Gunicorn on $PORT
            healthCheckPath: /api/health
                  │ DATABASE_URL (TLS session pooler)
                  ▼
            Supabase PostgreSQL (external, persistent)
```

CI verification and Render deployment are **distinct** mechanisms. `render.yaml` sets `autoDeploy: true` on branch `main`; pushing to another branch does not deploy automatically.

## Why Render?
- One free Docker web service with HTTPS and `/api/health` readiness checks; blueprint creates no VM, cluster, Terraform or paid worker.
- Free-tier limits shape the design: 512 MB RAM, limited CPU, sleep/cold start after idle, ephemeral filesystem. Gunicorn runs 1 worker × threads; optional Sentry and log drain are disabled when unset.
- Trade-off: no in-container LLM hosting or local SQLite persistence in production.

## Why Supabase PostgreSQL?
- Render's ephemeral disk makes local SQLite unsafe for production state (sessions, encrypted credentials metadata, plans, operations, audit logs).
- Supabase free project provides managed PostgreSQL and a TLS session pooler compatible with Render free networking.
- **Supabase Auth is not used.** Flask owns authentication with hashed server-side sessions.
- `DATABASE_URL`, `FLASK_SECRET_KEY` and `CREDENTIAL_MASTER_KEY` are set only in Render Environment (`sync: false` in `render.yaml`). Never commit real values.

## Why Docker?
- Root multi-stage `Dockerfile`: `node:24-alpine` builds the Vite SPA, `python:3.12-slim` runs the installed backend, copies `frontend/dist` to `/app/static`, runs as non-root `app`, exposes `10000` and checks `/api/health`.
- Single-origin serving avoids cross-site cookie/CORS complexity.
- Limitation: Docker CLI is not installed on the authoring workstation, so `docker build` is verified in CI rather than locally. `docker-compose.yml` provides a local dev app + Postgres 16 stack.

## Why GitHub + GitHub Actions?
- Public showcase repository `https://github.com/shravan2omkar/MultiCloudApp-Showcase`.
- CI verifies backend tests/lint, frontend typecheck/tests/build, Playwright E2E, Docker build, `pip-audit`, `npm audit` and `gitleaks`; `.gitleaks.toml` allowlists only documented public test fixtures.
- Secret hygiene: legacy sensitive artifacts were removed from the Git index only and remain on disk and the safety branch; clean orphan release branches contain no legacy history.

## Startup and verification
1. Container starts `backend/scripts/start.sh` → `alembic upgrade head` (when `RUN_MIGRATIONS=true`) → Gunicorn (`app:create_app()`).
2. Liveness: `GET /health` (never touches DB).
3. Readiness: `GET /ready`, `/api/ready`, `/api/health` (DB `SELECT 1` + required tables; `503` when not ready).
4. Catalog: `GET /api/meta` → `2026-12-26.1`.
5. Auth availability: `GET /api/auth/providers` → shows which OAuth providers are actually configured on the running service.

**Current honesty note:** live host returned HTTP 502 on 2026-12-28 and production OAuth was reported unconfigured on 2026-12-27. Treat live sign-in and live provider operations as unverified until those checks pass.
