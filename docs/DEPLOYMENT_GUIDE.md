# Deployment Guide

This is the end-to-end operator guide for deploying MultiCloud Control Center
as **one free Render web service** with an **external PostgreSQL database**
(Supabase free tier recommended). It covers environment configuration, database
migrations, verification, release and rollback.

> Status note: the repository contains the deployment configuration and it has
> been verified locally (tests, production build, production-configuration
> browser checks) and published to the public showcase repository. It has
> **not** been deployed to Render yet. Deployment requires explicit
> authorization and operator credentials.

## 1. Architecture being deployed

- Root `Dockerfile` (multi-stage): builds the React/Vite SPA with Node 24, then
  installs Python 3.12 runtime dependencies and copies `frontend/dist` into
  `/app/static`.
- Single origin: Flask serves the API under `/api/*`, health probes at
  `/health`, `/ready`, `/api/health`, and the SPA for every other path.
- `backend/scripts/start.sh` runs `alembic upgrade head` (when
  `RUN_MIGRATIONS=true`) and then Gunicorn on `$PORT` (default `10000`).
- `render.yaml` defines one `web` service on the `free` plan, no databases, no
  clusters, no Terraform.

## 2. Complete environment-variable checklist

### Required in production

| Variable | Example / generation | Notes |
| --- | --- | --- |
| `APP_ENV` | `production` | Set by blueprint. Enables production guards. |
| `FLASK_SECRET_KEY` | `openssl rand -hex 32` | Required; startup fails if missing. |
| `CREDENTIAL_MASTER_KEY` | `openssl rand -base64 32` | Must decode to exactly 32 bytes. Losing it makes stored credentials undecryptable. |
| `DATABASE_URL` | `postgresql://...` Supabase session pooler URI + `?sslmode=require` | `postgres://` and `postgresql://` are normalised to `postgresql+psycopg://`. Required in production. |

### Sign-in

| Variable | Required | Notes |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | for Google sign-in | OAuth web client. |
| `GOOGLE_REDIRECT_URI` | recommended | `https://<service>.onrender.com/api/auth/google/callback` |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | for GitHub sign-in | GitHub OAuth App. |
| `GITHUB_REDIRECT_URI` | recommended | `https://<service>.onrender.com/api/auth/github/callback` |
| `DEV_AUTH_ENABLED` | never in production | Startup fails if `true` with `APP_ENV=production`. |
| `ADMIN_EMAILS` | optional | Comma-separated verified emails flagged `is_admin` on sign-in. |

### URLs, cookies and CORS

| Variable | Default | Notes |
| --- | --- | --- |
| `BACKEND_URL` | `RENDER_EXTERNAL_URL` or `http://localhost:5000` | Public origin; used for OAuth callbacks. |
| `FRONTEND_URL` | `BACKEND_URL` | Public origin; single-origin default. |
| `CORS_ORIGINS` | `FRONTEND_URL` | Comma-separated allowed origins. |
| `COOKIE_SECURE` | `true` in production | Set by blueprint. |
| `COOKIE_SAMESITE` | `None` in production | `None` requires `COOKIE_SECURE=true`. |
| `SESSION_COOKIE_NAME` | `mc_session` | |
| `SESSION_TTL_HOURS` | `24` | |
| `TRUST_PROXY` | `true` | Respect proxy headers from Render. |

### Application behaviour

| Variable | Default | Notes |
| --- | --- | --- |
| `DEMO_MODE_ENABLED` | `true` | Clearly labelled demo records; no cloud calls. |
| `AWS_ALLOWED_REGIONS` | `ap-south-1,us-east-1,us-west-2,eu-central-1` | Policy allowlist. |
| `AWS_VERIFIED_ACCOUNT_IDS` | empty | Accounts whose Free-plan eligibility an operator verified. |
| `GCP_VERIFIED_PROJECT_IDS` | empty | Projects an operator verified. |
| `RATE_LIMIT_ENABLED` | `true` | DB-backed rate limiting. |
| `RUN_MIGRATIONS` | `true` in container | Runs `alembic upgrade head` at start. |
| `AUTO_CREATE_SCHEMA` | `false` in production | Set by blueprint; migrations are authoritative. |
| `FRONTEND_DIST_DIR` | `/app/static` in image | Built SPA location. |
| `LOG_LEVEL` | `INFO` | |

### Database and runtime tuning

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_POOL_SIZE` | `3` | SQLAlchemy pool size. |
| `DATABASE_MAX_OVERFLOW` | `2` | |
| `PROVIDER_CONNECT_TIMEOUT` | `5` | Seconds. |
| `PROVIDER_READ_TIMEOUT` | `12` | Seconds. |
| `GUNICORN_WORKERS` | `1` | Keep 1 on the free plan. |
| `GUNICORN_THREADS` | `8` | |
| `GUNICORN_TIMEOUT` | `60` | |

### Optional observability (leave unset to disable)

| Variable | Notes |
| --- | --- |
| `APP_RELEASE` | Release label; falls back to `RENDER_GIT_COMMIT`. |
| `SENTRY_DSN` | Enables scrubbed error reporting. |
| `SENTRY_TRACES_SAMPLE_RATE` | `0.0`–`1.0`, default `0.0`. |
| `LOG_DRAIN_URL` / `LOG_DRAIN_TOKEN` | Enables async redacted NDJSON drain when both are set. |

See [`MONITORING_GUIDE.md`](MONITORING_GUIDE.md) for details.

## 3. Pre-deployment checklist

1. Confirm `.gitattributes` limits LFS to `*.exe` and `*.zip`, and that
   `git check-attr filter` reports `unspecified` for source, docs and config files.
2. Confirm no secrets are tracked: run the publication scan described in
   `PUBLICATION_MANIFEST.md` and CI's gitleaks job.
3. Run the full local verification suite (see section 7).
4. Create the Supabase project and copy the **session pooler** URI (IPv4
   compatible on Render free). URL-encode special characters in the password and
   append `?sslmode=require` if absent.
5. Create OAuth apps with the final Render callback URLs.
6. Generate `FLASK_SECRET_KEY` and `CREDENTIAL_MASTER_KEY` with a password
   manager or `openssl`. Store them securely; never commit them.

## 4. Deploy steps (Render Blueprint)

1. Push the approved clean `main` branch to GitHub (requires explicit authorization). The clean `feature/public-showcase` branch has identical application code for review.
2. Render → **New → Blueprint** → select the repository and the `main` branch. `render.yaml` targets `main`.
3. Fill every `sync: false` variable from the checklist above.
4. Apply. The first build runs the Dockerfile, then `start.sh` runs migrations
   and starts Gunicorn.
5. Verify (section 5).

## 5. Post-deploy verification

| Check | Expected |
| --- | --- |
| `GET https://<service>.onrender.com/health` | `200`, `alive: true`, `environment: production` |
| `GET https://<service>.onrender.com/ready` | `200`, `ready: true`, `database: ok`, `schema.status: ok` |
| `GET https://<service>.onrender.com/api/health` | `200`, `ready: true` |
| `GET /api/meta` | `catalog_version: "2026-12-26.1"` |
| Open `/` and hard-refresh `/app/executive` | SPA loads (no 404) |
| Sign in with Google/GitHub | `/api/auth/me` returns `authenticated: true` and a CSRF token |
| `/api/auth/providers` | `dev: false` in production |
| `POST /api/auth/dev-login` | `404` |
| Executive Command Center | renders seven sections; unavailable metrics show `—` |
| Response headers | `X-Content-Type-Options`, `X-Frame-Options`, CSP `frame-ancestors 'none'`, `X-Request-Id`, `X-Correlation-Id` |
| Render logs | JSON lines, no secrets |

## 6. Release and rollback

### Release

1. Ensure CI is green on the branch (backend, frontend, E2E, dependency audit,
   gitleaks, Docker build).
2. Record the commit SHA and set `APP_RELEASE` to it (or rely on
   `RENDER_GIT_COMMIT`).
3. Push with authorization. Render auto-deploys `main` (or trigger a manual deploy).
4. Run the post-deploy verification table.
5. Tag the release in Git and update `docs/RELEASE_NOTES.md`.

### Rollback

- **Application rollback**: Render dashboard → service → **Deploys** → select
  the previous successful deploy → **Rollback**. This restores the previous
  container image without touching the database.
- **Database migrations**: Alembic migrations are additive. If a release added
  a migration, rolling back the app image is safe as long as the new columns are
  nullable/defaulted (current migrations are). Do **not** run `alembic
  downgrade` against production unless you have a verified backup and have
  reviewed the downgrade path.
- **Configuration rollback**: environment variable changes take effect on the
  next deploy/restart. Keep a record of previous values in your secret manager.
- **Emergency mitigation**: if the app is unhealthy, Render's health check
  (`/api/health`) will stop routing to the failed instance. Check `/health`
  (process) vs `/ready` (database/schema) to distinguish app vs database
  problems.

## 7. Local verification commands

```bash
# From the repository root
# Backend
cd backend
python -m pytest -q
python -m ruff check app tests
python -m pip_audit -r requirements.txt

# Frontend
cd ../frontend
npm ci
npm run typecheck
npm test
npm run build
npm run e2e

# Alembic smoke against a throwaway SQLite database
cd ../backend
DATABASE_URL="sqlite+pysqlite:///./alembic-smoke.db" python -m alembic upgrade head
rm -f ./alembic-smoke.db
```

The root image build is verified by the CI `docker-build` job. See
[`RENDER_DEPLOYMENT.md`](RENDER_DEPLOYMENT.md) for Supabase/OAuth specifics and
[`BACKUP_RESTORE.md`](BACKUP_RESTORE.md) for backups.
