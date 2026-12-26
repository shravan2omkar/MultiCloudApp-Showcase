# MultiCloud Control Center

A free-tier-first control plane for **AWS EC2**, **Google Compute Engine** and **Oracle Cloud Infrastructure Compute**.

It lets a signed-in user connect least-privilege cloud credentials, inspect their instances, and provision or manage VMs **only through a central, server-side, fail-closed free-tier policy engine**. The engine uses exact allowlists, never upgrades or falls back to paid configurations, requires explicit confirmation before provisioning, and records every decision in an audit log.

> **Honesty note:** the app never claims a deployment is “100% free”. A policy result of **eligible** means the requested configuration matches the versioned allowlist — not that the provider cannot bill you for overages, egress, public IPs or account terms. See [`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md).

## Features

- **Single-origin production deployment** — one Docker image serves the React SPA and Flask API; a Render blueprint creates one free web service and nothing else.
- **Google, GitHub and (non-production) development sign-in** — server-side sessions, HTTP-only cookies, CSRF protection, rate limiting and tenant isolation.
- **Encrypted credential vault** — AWS keys, GCP service-account JSON and OCI API signing keys are validated with the provider, encrypted with AES-256-GCM using a server-held master key, and never returned in plaintext or logged.
- **Unified provider adapters** — `validate_credentials`, `list_instances`, `create_instance`, `get_instance`, `start/stop/reboot/terminate_instance`, `list_regions`, `list_machine_types`, `list_images`, `get_account_eligibility`, `get_account_usage` for AWS, GCP and OCI.
- **Central policy engine** — allowlisted regions, machine types, images, disk types/sizes, instance counts and OCI Always Free quotas; public IP requests are flagged potentially chargeable and blocked; unknown or unverifiable configurations fail closed.
- **Two-phase provisioning** — `POST /api/instances/plan` evaluates policy and issues a short-lived one-time confirmation token; `POST /api/instances/confirm` re-evaluates policy, consumes the token and only then calls the provider.
- **Guarded lifecycle actions** — start/reboot require the instance to be in the verified free-tier catalog; stop/terminate are allowed; terminate requires explicit confirmation; failures are recorded as operations.
- **Clearly labelled demo mode** — simulated inventory records marked `DEMO DATA - not a real cloud resource`; they never call provider APIs and are stored only in the user's tenant.
- **Full audit trail** — policy checks, confirmations, blocked requests, credential changes and provider operations; secrets are scrubbed from details.
- **Executive Command Center** — seven sections (business overview, reliability, multi-cloud operations, security & governance, cost governance, automation & productivity, deployment & incidents) with sourced metrics, definitions, timestamps and `LIVE` / `DEMO` / `UNAVAILABLE` labels. Metrics without a trustworthy source are shown as `—`, never estimated.
- **Observability** — structured JSON logs with redaction, request/correlation IDs, in-process request metrics, liveness/readiness probes (`/health`, `/ready`, `/api/health`), optional Sentry error reporting with PII scrubbing and an optional asynchronous log drain. All external integrations are no-ops when unset.
- **Tested** — pytest suite (policy, crypto, auth, credentials, provisioning, tenant isolation, provider contract, mocked AWS/GCP/OCI adapters, observability and Executive APIs), Vitest/React Testing Library frontend suite, Playwright/Chromium browser E2E suite, Docker build check and CI workflow.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite 7, TypeScript, React Router 7, plain CSS design system |
| Backend | Python 3.12+, Flask 3, Gunicorn, SQLAlchemy 2, Alembic, Pydantic 2 |
| Database | PostgreSQL (Supabase or any Postgres); SQLite for tests/local dev |
| Cloud SDKs | boto3, google-cloud-compute, google-auth, oci |
| Security | AES-256-GCM (`cryptography`), HTTP-only session cookies backed by hashed server-side sessions, per-session CSRF tokens, in-process rate limiting |
| Deployment | Root multi-stage Dockerfile + `render.yaml` (single free Render web service) |
| CI | GitHub Actions: pytest, ruff, Vitest, typecheck, Vite build, Playwright E2E, Docker build, pip-audit, npm audit, gitleaks |

## Repository layout

```text
backend/
  app/
    auth/           OAuth (Google/GitHub), sessions, CSRF, auth routes
    policies/       Versioned free-tier catalog and policy engine
    providers/      Unified adapter base + aws.py, gcp.py, oci.py
    routes/         credentials, providers, instances, meta/dashboard/audit,
                    health probes and Executive overview APIs
    security/       AES-256-GCM cipher, token helpers, rate limiting
    services/       credential storage, provisioning workflow, audit helpers,
                    health checks and Executive metrics aggregation
    observability.py In-process metrics registry and optional Sentry
    logging_config.py JSON logging, redaction and optional log drain
    config.py       Environment-only settings with production guards
    models.py       SQLAlchemy models
  migrations/       Alembic migration (0001_initial)
  scripts/start.sh  Runs migrations then Gunicorn
  scripts/e2e_server.py  Ephemeral server used only by Playwright E2E
  tests/            Pytest suite (no real cloud calls or credentials)
frontend/
  src/
    pages/          Landing, Login, Dashboard, Executive, Providers, Instances,
                    Detail, Create (10-step wizard), Policy, Audit, Profile, Help
    components/     Layout, ErrorBoundary, UI primitives, PolicyDecisionView
    api.ts/auth.tsx API client (CSRF aware) and auth context
  src/test/         Vitest + React Testing Library tests
  e2e/              Playwright browser E2E specs
docs/               Architecture, security, free-tier policy, provider setup,
                    Render deployment, monitoring, deployment, backup/restore,
                    release notes, user guide, troubleshooting
render.yaml         Render blueprint (one free web service, external database)
Dockerfile          Root multi-stage single-origin production image
docker-compose.yml  Local dev stack (app + Postgres)
.github/workflows/  CI pipeline
PUBLICATION_MANIFEST.md  Release contents, exclusions and verification evidence
```

This release branch contains only the application, tests, documentation and deployment configuration. **The application and Render blueprint never invoke Terraform, EKS, Kubernetes, EC2 creation via IaC, or any paid infrastructure.** Legacy EKS/Terraform material, Terraform state, config dumps, logs, old screenshots and local checkpoint documents are not part of this release branch.

## Quick start

### Option A — Docker Compose (app + PostgreSQL, local dev)

```bash
docker compose up --build
# open http://localhost:10000 and use the Development sign-in form
```

The Compose file uses throwaway development secrets and enables `DEV_AUTH_ENABLED` **only** with `APP_ENV=development`.

### Option B — Run backend and frontend separately

Prerequisites: Python 3.12+, Node.js 20+ (CI uses 24).

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
export APP_ENV=development DEV_AUTH_ENABLED=true FLASK_SECRET_KEY=dev-secret-key CREDENTIAL_MASTER_KEY=$(python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
alembic upgrade head
python -m flask --app 'app:create_app()' run --port 5000

# Frontend (second terminal)
cd frontend
npm install
npm run dev   # http://localhost:5173, proxies /api to http://localhost:5000
```

With no `DATABASE_URL`, development defaults to SQLite at `backend/dev.db`. For production, PostgreSQL is required (`DATABASE_URL`).

### Option C — Single-origin production image

```bash
docker build -t multicloud-control-center .
docker run --rm -p 10000:10000 \
  -e APP_ENV=production \
  -e FLASK_SECRET_KEY="$(openssl rand -hex 32)" \
  -e CREDENTIAL_MASTER_KEY="$(openssl rand -base64 32)" \
  -e DATABASE_URL="postgresql+psycopg://user:pass@host:5432/dbname" \
  -e GOOGLE_CLIENT_ID=... -e GOOGLE_CLIENT_SECRET=... \
  multicloud-control-center
```

The container runs `alembic upgrade head` then Gunicorn on `$PORT` (default 10000), serving the SPA at `/` and the API at `/api/*`.

## Configuration

All configuration is read from environment variables. Never commit real values.

| Variable | Required | Notes |
| --- | --- | --- |
| `APP_ENV` | prod: `production` | `development` (default), `testing`, `production`. Alias: `ENVIRONMENT`. |
| `FLASK_SECRET_KEY` | yes | Long random value; startup fails if missing. Required server secret (not used as the session token: sessions are random tokens stored hashed). |
| `CREDENTIAL_MASTER_KEY` | yes | Base64-encoded **exactly 32 bytes** (256-bit). `openssl rand -base64 32`. Losing/rotating it makes stored credentials undecryptable. |
| `DATABASE_URL` | yes in production | `postgresql+psycopg://...`. `postgres://` / `postgresql://` URLs from Supabase/Render are normalised automatically. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | optional | Enables Google OAuth sign-in. |
| `GOOGLE_REDIRECT_URI` | optional | Defaults to `${BACKEND_URL}/api/auth/google/callback`. |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` / `GITHUB_REDIRECT_URI` | optional | Enables GitHub OAuth sign-in. |
| `BACKEND_URL` | recommended | Public origin of the app; falls back to `RENDER_EXTERNAL_URL` then `http://localhost:5000`. |
| `FRONTEND_URL` | optional | Public origin; defaults to `BACKEND_URL` (single-origin). |
| `CORS_ORIGINS` | optional | Comma-separated origins; defaults to `FRONTEND_URL`. Cookies use `SameSite=None; Secure` in production, so cross-site setups must list the frontend origin and use HTTPS. |
| `COOKIE_SECURE` / `COOKIE_SAMESITE` | optional | Production defaults: `true` / `None`. `SameSite=None` requires secure cookies. |
| `DEV_AUTH_ENABLED` | never in production | Enables the local development login; startup fails if enabled with `APP_ENV=production`. |
| `DEMO_MODE_ENABLED` | optional | Default `true`; enables clearly labelled demo records. |
| `ADMIN_EMAILS` | optional | Comma-separated emails flagged as admin. |
| `AWS_ALLOWED_REGIONS` | optional | Comma-separated AWS region allowlist. Default: `ap-south-1,us-east-1,us-west-2,eu-central-1`. |
| `AWS_VERIFIED_ACCOUNT_IDS` | optional | AWS account IDs whose Free-plan eligibility an operator has verified. |
| `GCP_VERIFIED_PROJECT_IDS` | optional | GCP project IDs explicitly verified by an operator. |
| `RUN_MIGRATIONS` | optional | Default `true` in the container entrypoint. |
| `AUTO_CREATE_SCHEMA` | optional | Defaults `true` outside production, `false` in production. |
| `RATE_LIMIT_ENABLED` | optional | Default `true`. |
| `LOG_LEVEL` | optional | Default `INFO`. |
| `APP_RELEASE` | optional | Release label for health/Sentry; falls back to `RENDER_GIT_COMMIT`, then `unknown`. |
| `SENTRY_DSN` | optional | Enables scrubbed Sentry error reporting; disabled when unset. |
| `SENTRY_TRACES_SAMPLE_RATE` | optional | `0.0`–`1.0`, default `0.0`. |
| `LOG_DRAIN_URL` / `LOG_DRAIN_TOKEN` | optional | Enables asynchronous redacted NDJSON log drain when both are set. |
| `FRONTEND_DIST_DIR` | optional | Directory with built SPA; defaults to `backend/static` (set to `/app/static` in the Docker image). |
| `SESSION_TTL_HOURS`, `SESSION_COOKIE_NAME`, `PROVIDER_CONNECT_TIMEOUT`, `PROVIDER_READ_TIMEOUT`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `TRUST_PROXY`, `GUNICORN_WORKERS`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT` | optional | Operational tuning. |

## Testing

```bash
# Backend
cd backend
pip install -r requirements-dev.txt
ruff check app tests
pytest -q

# Frontend
cd frontend
npm ci
npm run typecheck
npm test
npm run build
npm run e2e        # builds the SPA, starts ephemeral SQLite servers, runs Chromium
```

The Playwright suite (`npm run e2e`) requires Chromium (`npm run e2e:install`)
and a Python interpreter with backend dependencies (it prefers `backend/.venv`,
or set `E2E_PYTHON`). It uses temporary SQLite databases and test-only secrets;
it never contacts cloud providers or a production database. All automated tests
are network-free and use mocked SDKs or fake providers — no real credentials or
cloud resources are needed.

## Deploying to Render

The Render blueprint targets `main`. The clean `feature/public-showcase` branch contains identical application code for review. Push the approved clean `main` branch to GitHub (with explicit authorization), create a Supabase (or other) PostgreSQL database, then apply `render.yaml` as a Blueprint. Provide `DATABASE_URL`, `FLASK_SECRET_KEY`, `CREDENTIAL_MASTER_KEY` and OAuth credentials in the Render dashboard. Optionally set `ADMIN_EMAILS` for the first administrator. The blueprint defines **only one free web service**; no VM, cluster or paid resource is created.

See [`docs/RENDER_DEPLOYMENT.md`](docs/RENDER_DEPLOYMENT.md) for the full Supabase, OAuth and Render steps.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, data model, request flows
- [`docs/SECURITY.md`](docs/SECURITY.md) — threat model, credential encryption, sessions, tenant isolation
- [`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md) — exact allowlists and decision logic
- [`docs/AWS_SETUP.md`](docs/AWS_SETUP.md) — least-privilege IAM policy and credential setup
- [`docs/GCP_SETUP.md`](docs/GCP_SETUP.md) — service account, APIs and billing read access
- [`docs/OCI_SETUP.md`](docs/OCI_SETUP.md) — IAM policy, API signing key and networking prerequisites
- [`docs/RENDER_DEPLOYMENT.md`](docs/RENDER_DEPLOYMENT.md) — Supabase + Render blueprint steps
- [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) — full environment checklist, release and rollback
- [`docs/MONITORING_GUIDE.md`](docs/MONITORING_GUIDE.md) — health probes, logging, metrics, Sentry and log drain
- [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md) — backup, restore and disaster recovery
- [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md) — release notes (unreleased 2.0.0)
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — using the dashboard, wizard, policy and audit views
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) — common errors and fixes
- [`PUBLICATION_MANIFEST.md`](PUBLICATION_MANIFEST.md) — release contents, exclusions and verification evidence

## License / usage

Use at your own risk with your own cloud accounts. You are responsible for reviewing cloud provider pricing, free-tier terms and IAM least privilege. This project does not guarantee zero cost.
