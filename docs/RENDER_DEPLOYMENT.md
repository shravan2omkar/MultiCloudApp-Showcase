# Render Deployment (single free web service + Supabase PostgreSQL)

The repository contains a root multi-stage `Dockerfile` and `render.yaml`. The blueprint creates **one Render free web service** and **no databases, VMs, clusters, Terraform resources or other paid infrastructure**. PostgreSQL is external (for example a Supabase free project).

> This guide never asks you to run Terraform, create EC2/EKS resources or deploy with credentials from this repository. This release branch contains no Terraform/EKS files.

## 1. Prerequisites

- A GitHub repository containing this project. Push the clean `main` branch; `render.yaml` targets `main`. The clean `feature/public-showcase` branch contains identical application code for review.
- A Render account.
- A PostgreSQL database reachable from Render over public networking. **Supabase** is the recommended free option.
- OAuth client credentials for the sign-in providers you want (Google and/or GitHub).

## 2. Create the Supabase database

1. Create a project at <https://supabase.com> (free tier). Wait for the database to become available.
2. Open **Project Settings → Database → Connection string → URI**.
3. Use the **Session pooler** connection string (it supports IPv4, which Render's free web service uses; the direct `db.<ref>.supabase.co` host may be IPv6-only).
4. It looks like:

   ```text
   postgresql://postgres.<project-ref>:<url-encoded-password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```

   Append `?sslmode=require` if not already present. URL-encode special characters in the password.
5. Keep this string secret; you will paste it into Render as `DATABASE_URL`.

Notes:

- The app normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://` automatically and uses `psycopg` 3.
- Migrations run automatically on container start (`alembic upgrade head`), creating tables in the `public` schema. No manual SQL is required.
- Supabase's direct host may be IPv6-only on free projects; the pooler string avoids that on Render free.

## 3. Create the Render Blueprint

1. Push the clean `main` branch to GitHub.
2. In Render: **New → Blueprint**, select the repository and the `main` branch. Render reads `render.yaml`.
3. The blueprint defines a single service:

   - **Name**: `multicloud-control-center` (type `web`, runtime `docker`, plan `free`, region `singapore`, branch `main`)
   - **Dockerfile**: `./Dockerfile` (builds frontend with Node, copies `dist` into `/app/static`, runs Gunicorn)
   - **Health check**: `/api/health` (readiness-compatible; `/health` is liveness and `/ready` is readiness)
   - **Auto deploy**: enabled

4. Render prompts for the required secrets marked `sync: false` (`FLASK_SECRET_KEY`, `CREDENTIAL_MASTER_KEY`, `DATABASE_URL`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`). Fill in the values below. Optional variables are set to empty values in the blueprint and can be added later in the Render dashboard. **Never commit secrets.**

| Variable | Required | Value / how to generate |
| --- | --- | --- |
| `APP_ENV` | set by blueprint | `production` |
| `FLASK_SECRET_KEY` | yes | `openssl rand -hex 32` (or another 64+ char random string) |
| `CREDENTIAL_MASTER_KEY` | yes | `openssl rand -base64 32` — must decode to exactly 32 bytes |
| `DATABASE_URL` | yes | Supabase pooler URI from step 2 (with `?sslmode=require`) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | optional | From Google Cloud OAuth client (see step 4); add in Render dashboard if desired |
| `GOOGLE_REDIRECT_URI` | optional | Defaults to `https://<your-service>.onrender.com/api/auth/google/callback` |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | yes for production sign-in | From a GitHub OAuth App |
| `GITHUB_REDIRECT_URI` | optional | Defaults to `https://<your-service>.onrender.com/api/auth/github/callback` |
| `BACKEND_URL` | optional | Defaults to Render's `RENDER_EXTERNAL_URL` |
| `FRONTEND_URL` | optional | Defaults to `BACKEND_URL` |
| `CORS_ORIGINS` | optional | Defaults to `FRONTEND_URL` |
| `AWS_ALLOWED_REGIONS` | set by blueprint | Comma-separated allowlist, default `ap-south-1,us-east-1,us-west-2,eu-central-1` |
| `AWS_VERIFIED_ACCOUNT_IDS` | optional | Comma-separated AWS account IDs you have verified for Free plan eligibility |
| `GCP_VERIFIED_PROJECT_IDS` | optional | Comma-separated GCP project IDs you have verified manually |
| `ADMIN_EMAILS` | optional | Comma-separated emails that should receive the `is_admin` flag on sign-in (first administrator setup) |
| `DEMO_MODE_ENABLED` | set by blueprint | `true` (clearly labelled local demo records) |
| `RUN_MIGRATIONS` | set by blueprint | `true` |
| `AUTO_CREATE_SCHEMA` | set by blueprint | `false` (Alembic migrations run instead) |
| `COOKIE_SECURE` | set by blueprint | `true` |
| `RATE_LIMIT_ENABLED` | set by blueprint | `true` |
| `APP_RELEASE` | optional | Release label for health/Sentry; defaults to `RENDER_GIT_COMMIT`. |
| `SENTRY_DSN` | optional | Enables scrubbed Sentry error reporting. Leave blank to disable. |
| `SENTRY_TRACES_SAMPLE_RATE` | optional | `0.0`–`1.0`, default `0.0`. |
| `LOG_DRAIN_URL` / `LOG_DRAIN_TOKEN` | optional | Enables async redacted NDJSON log drain when both are set. |

`BACKEND_URL`/`FRONTEND_URL` fall back to Render's `RENDER_EXTERNAL_URL` when left blank, and OAuth redirect URIs fall back to `BACKEND_URL` plus the provider callback path. Set them explicitly only if you use a custom domain or separate frontend origin.

5. Click **Apply / Deploy**. The first build installs Node dependencies, builds the Vite bundle, installs Python requirements into the image, then starts the container. `start.sh` runs `alembic upgrade head`, then Gunicorn on Render's `$PORT` (default 10000) with 1 worker and 8 threads.

6. Confirm `https://<your-service>.onrender.com/api/health` returns HTTP 200 with `"status": "ok"` and `"database": "ok"`. `/health` (liveness) and `/ready` (readiness) are also available; see [`MONITORING_GUIDE.md`](MONITORING_GUIDE.md).

## 4. Configure OAuth redirect URIs

### Google

1. Google Cloud console → **APIs & Services → OAuth consent screen** (External; publish or add test users) → **Credentials → Create credentials → OAuth client ID → Web application**.
2. Authorized redirect URI: `https://<your-service>.onrender.com/api/auth/google/callback`.
3. Put the client ID/secret in Render (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`).
4. Sign-in requires `email_verified === true`.

### GitHub (optional)

1. GitHub → **Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Homepage URL: `https://<your-service>.onrender.com`.
3. Authorization callback URL: `https://<your-service>.onrender.com/api/auth/github/callback`.
4. Put client ID/secret in Render (`GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`).

No OAuth client secret or master key belongs in the repository or frontend build. Development login (`DEV_AUTH_ENABLED`) is rejected when `APP_ENV=production`.

## 5. First administrator setup

The application is multi-tenant with strict per-user isolation; there is no shared admin console in the user UI.

1. In Render → your service → **Environment**, add `ADMIN_EMAILS` as a comma-separated list of the administrator's verified sign-in email(s), for example `you@example.com`. (The blueprint includes `ADMIN_EMAILS` with `sync: false`.)
2. Sign in with that Google/GitHub account. On first sign-in the user row gets `is_admin = true`; existing users matching the list are upgraded on next sign-in.
3. Confirm via `GET /api/auth/me`: `user.is_admin` is `true`. The flag is surfaced for future separated admin functionality; normal cloud operations remain scoped to each user's own credentials and resources.
4. Additional administrators can be added later by updating `ADMIN_EMAILS` and redeploying. Keep this list minimal.

## 6. Post-deploy checks

1. `GET /api/health` → 200, database ok; `GET /health` → 200 liveness; `GET /ready` → 200 ready with schema ok.
2. `GET /api/meta` → `catalog_version: "2026-12-26.1"`, policies listed.
3. Open `/` → landing page loads from Flask (single origin). Hard-refreshing `/app/instances` must serve the SPA, not 404.
4. Sign in with Google; `/api/auth/me` returns `authenticated: true` and a CSRF token.
5. Connect a provider with a least-privilege credential; confirm validation succeeds and no secret appears in the Network tab responses.
6. Run a policy plan; confirm a blocked configuration (e.g. public IP, larger disk) is rejected, and nothing is provisioned until explicit confirmation.

## 7. Operations

- **Logs**: Render dashboard → service → Logs. Logs are structured JSON with redaction; probe routes are excluded from request logs; secrets are never logged. Optional Sentry/log drain setup is in [`MONITORING_GUIDE.md`](MONITORING_GUIDE.md). Backups and restore are in [`BACKUP_RESTORE.md`](BACKUP_RESTORE.md); full release/rollback steps are in [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md).
- **Migrations**: automatic on each deploy. If you disable `RUN_MIGRATIONS`, run `alembic upgrade head` manually against `DATABASE_URL`.
- **Secret rotation**:
  - `CREDENTIAL_MASTER_KEY`: rotate only by reconnecting credentials (old ciphertext becomes undecryptable). Use a new key and have users delete/re-add credentials, or implement a migration tool first.
  - `FLASK_SECRET_KEY`: update and redeploy.
  - OAuth secrets: rotate in the provider console and Render.
  - Database password: rotate in Supabase and update `DATABASE_URL`.
- **Free plan behaviour**: Render free web services spin down after inactivity; the first request after idle has a cold start. The app also imports three cloud SDKs, so memory use is non-trivial but fits the free instance.
- **Scaling**: the default Gunicorn `1 worker × 8 threads` suits the free plan. If you raise workers, the DB-backed rate limiter and sessions remain consistent; SQLite should not be used in production.
- **Supabase pooler**: keep the session pooler URL and SSL enabled. If you see connection limits under load, lower `DATABASE_POOL_SIZE` (default 3) or use Supabase's transaction pooler URL on port 6543 (SQLAlchemy compatibility can require `pool_pre_ping` / no prepared statements; session pooler is the supported default).
- **No infrastructure side effects**: redeploying only rebuilds the app container and runs Alembic. It does not create or destroy cloud instances, EKS clusters, Terraform resources or paid services.

## 8. Troubleshooting Render

See [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) for boot errors, Supabase connection issues, OAuth redirect mismatches, cookie/CSRF problems and policy blocks.
