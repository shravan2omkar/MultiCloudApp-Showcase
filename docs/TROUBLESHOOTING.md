# Troubleshooting

Start with the service health endpoint and logs:

- `GET https://<your-service>/api/health` → expect `200` and `{"status":"ok","database":"ok",...}` (the endpoint is unauthenticated and excluded from request logs).
- Render: **Dashboard → service → Logs**. Request logs include a request ID; unexpected errors return that ID without internals.
- Check `GET /api/meta` (should include `catalog_version`).

## Startup / deployment

### `FLASK_SECRET_KEY is required` / `CREDENTIAL_MASTER_KEY is required` / `DATABASE_URL is required`
Production (`APP_ENV=production`) refuses to boot without these. Set them in the Render dashboard (or your environment). Generate:
- `FLASK_SECRET_KEY`: `openssl rand -hex 32`
- `CREDENTIAL_MASTER_KEY`: `openssl rand -base64 32` (must decode to exactly 32 bytes)
- `DATABASE_URL`: PostgreSQL URL, e.g. the Supabase session pooler URI with `?sslmode=require`.

### `CREDENTIAL_MASTER_KEY must decode to 32 bytes` or invalid base64
Generate `openssl rand -base64 32`; don't use a passphrase or hex string. The app requires base64-encoded 256-bit key material. Rotating this key makes existing stored credentials undecryptable — have users disconnect and reconnect (or implement a re-encryption migration first).

### `DEV_AUTH_ENABLED is not allowed in production`
Remove `DEV_AUTH_ENABLED` (or set it false) when `APP_ENV=production`. It is only for local development and Docker Compose. Use Google/GitHub OAuth in production.

### `COOKIE_SAMESITE=None requires COOKIE_SECURE=true` (or similar)
Production defaults are `COOKIE_SAMESITE=None` and `COOKIE_SECURE=true`. If you set `COOKIE_SAMESITE=None`, `COOKIE_SECURE` must be `true`. For same-origin deployments you can set `COOKIE_SAMESITE=Lax` and optionally `COOKIE_SECURE=true` (still required over HTTPS).

### App boots but `/api/health` shows `database: "error"` / HTTP 503
- Verify `DATABASE_URL` is reachable from Render.
- For Supabase free projects, the direct `db.<ref>.supabase.co` host may be IPv6-only. Use **Connect → Session pooler** URI on port `5432` with `?sslmode=require`.
- URL-encode special characters in the DB password (e.g. `@` → `%40`).
- `postgres://` and `postgresql://` URLs are normalised to `postgresql+psycopg://` automatically; `postgresql+psycopg://` works as-is.
- Confirm the database isn't paused (Supabase free projects may pause after inactivity) and connection limits aren't exhausted. Lower `DATABASE_POOL_SIZE` if needed.

### Migrations fail on start (`alembic upgrade head`)
- Confirm the DB user can create tables/indexes in `public`.
- Ensure `RUN_MIGRATIONS` isn't disabled and then expected to run elsewhere; if disabled, run `alembic upgrade head` manually with `DATABASE_URL` set.
- If the schema was hand-modified, create an Alembic baseline rather than dropping production data.

### Docker build fails in CI/Render
- Frontend: `npm ci` requires `frontend/package-lock.json` to be committed and in sync with `package.json`; run `npm install` locally and commit the lockfile.
- Backend: `requirements.txt` pins avoid vulnerable `cryptography` (<50) and compatible `pyopenssl`/`oci` versions. If dependency resolution changes, run `pip install -r backend/requirements-dev.txt` and tests before updating pins.
- The build context excludes `frontend/dist`, `node_modules`, docs, infrastructure and secrets via `.dockerignore`; don't rely on files excluded there.

## Authentication / sessions

### Login page says no sign-in method is configured
Either configure an OAuth app (`GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` and/or `GITHUB_*`) or, for local development only, set `APP_ENV=development` and `DEV_AUTH_ENABLED=true`.

### OAuth `redirect_uri_mismatch` (Google) or GitHub callback error
The redirect URI sent by the server must exactly match the one registered with the provider (scheme, host, path, no trailing slash surprises).
- Default: `${BACKEND_URL}/api/auth/google/callback` or `${BACKEND_URL}/api/auth/github/callback`.
- If `BACKEND_URL` is unset it falls back to Render's `RENDER_EXTERNAL_URL`, then `http://localhost:5000`. Setting `GOOGLE_REDIRECT_URI` / `GITHUB_REDIRECT_URI` explicitly overrides it.
- Behind a proxy/custom domain, set `BACKEND_URL` (and `FRONTEND_URL`) to the public origin.

### `origin_not_allowed` / CSRF failures on mutations
- Mutations require the `X-CSRF-Token` header returned by `/api/auth/me` or the login response. The bundled SPA does this automatically; custom API clients must fetch `/api/auth/me` first and send the token.
- For mutating requests that carry an `Origin` header, the server validates it against allowed origins/request host. In production, set `FRONTEND_URL` (defaults to `BACKEND_URL`) and, for separate origins, `CORS_ORIGINS` to the frontend origin.
- If you're testing with a separate frontend port, add it to `CORS_ORIGINS` and ensure cookies can be sent (`COOKIE_SAMESITE`/HTTPS rules above).

### Logged out unexpectedly / cookie not set
- Production requires HTTPS for `Secure` cookies; test over `https://` (Render provides HTTPS).
- Session lifetime defaults to 24 hours (`SESSION_TTL_HOURS`). Expired or revoked sessions return 401 and the SPA redirects to `/login`.
- Cross-site deployments need `COOKIE_SAMESITE=None`, `COOKIE_SECURE=true`, and both origins configured. Same-origin (default Render image) needs no cross-site settings.

### `rate_limited` (HTTP 429)
Auth, credential validation, planning/confirmation, actions and demo seeding have per-IP/user fixed-window limits stored in the database. Wait for the `Retry-After` period. If limits are hit by legitimate shared-NAT users, adjust limits in code or front the app with edge rate limiting — do not disable protection in production.

## Provider credentials

### Validation fails
- **AWS**: confirm the key is active, not an access key for a root account, and has `sts:GetCallerIdentity` and `ec2:DescribeRegions`. Temporary credentials also need `aws_session_token`. Clock skew can cause signature errors.
- **GCP**: confirm the JSON is a complete service-account key (`"type": "service_account"` with `private_key` and `client_email`), includes `project_id` or pass `project_id`, and the service account has Compute Engine access (`roles/compute.instanceAdmin.v1` or equivalent). Enable `compute.googleapis.com` and `cloudbilling.googleapis.com`.
- **OCI**: confirm tenancy OCID, user OCID, fingerprint and PEM match the same API key; if the PEM is encrypted, supply its passphrase. The region field must be the tenancy **home region**. Reading region subscriptions and instances requires the policies in [OCI_SETUP.md](OCI_SETUP.md).

### `requires_verification` eligibility
This is fail-closed by design:
- **AWS**: the adapter could not automatically confirm Free-plan eligibility. If you have genuinely verified the account, add its 12-digit account ID to `AWS_VERIFIED_ACCOUNT_IDS` and redeploy.
- **GCP**: either add the billing read permission so the adapter can read `billingInfo` (`billingEnabled: true`), or have an operator confirm eligibility and add the project ID to `GCP_VERIFIED_PROJECT_IDS`.
- **OCI**: home region couldn't be read from the tenancy region subscriptions; verify the credential policies and home region.

### Login fails after connecting a credential / decryption fails
The credential was encrypted with a different `CREDENTIAL_MASTER_KEY` (e.g. key was rotated) or the DB row was copied across environments. Disconnect and reconnect the provider credential; disconnect does not affect cloud resources.

## Provisioning / policy blocks

### `policy_blocked` with public IP
`assign_public_ip: true` is intentionally blocked for all providers because public/external IPv4 addresses are potentially chargeable and eligibility cannot be verified. Leave it unchecked. Configure private access (VPN/bastion) outside this app if needed.

### `policy_blocked` machine type / disk / image / region
The request wasn't in the exact catalog allowlist. Use the wizard choices (which come from `/api/meta` and provider discovery). The engine never auto-upgrades or falls back. Examples:
- AWS disk > 30 GB or non-EBS type, or machine type not in `t3.micro/t3.small/t4g.micro/t4g.small`;
- GCP machine type other than `e2-micro`, disk other than `pd-standard` > 30 GB, or non-Always-Free region;
- OCI boot volume < 50 GB or total storage > 200 GB, non-home region, A1 beyond 2 OCPU/12 GB total, or more than 2 AMD Micro instances.

### `provider_error` "out of host capacity" (OCI A1) or capacity errors
Provider capacity is outside the app's control. It reports the real error and does not switch to a paid shape or another region. Try again later or use an allowlisted `VM.Standard.E2.1.Micro` if quota permits.

### "No existing subnet/network" or default network errors
The app never creates VPCs/subnets/security groups. Create networking yourself in the provider console:
- **AWS**: ensure a default VPC, a subnet and default security group exist, or expand Networking in step 9/wizard and provide an existing `subnet_id` (and optional `security_group_ids`).
- **GCP**: default network must exist in the project.
- **OCI**: a subnet must exist in the selected compartment/home region; create the VCN/subnet in the OCI console first.

### Confirmation token errors (`confirmation_expired`, `confirmation_used`, `invalid_confirmation`)
Plan tokens are one-time and expire after 10 minutes. Any spec change or page reload invalidates the plan. Re-run the policy check and confirm again. A confirmation may also fail with `policy_blocked` if eligibility/quota changed between plan and confirm — nothing is provisioned in that case.

### Provision request accepted but instance not visible yet
Provisioning can be asynchronous at the provider. Use **Refresh from providers** on the inventory page; the operation status and provider request ID are shown in the wizard result and audit log. If the provider call failed, the operation is recorded as `failed` with the provider error.

## UI / frontend

### Refreshing `/app/instances` returns 404 on Render
The production image serves the SPA fallback from `FRONTEND_DIST_DIR` (`/app/static`). If deploying the API-only `backend/Dockerfile`, the SPA isn't bundled. Use the root `Dockerfile` (as `render.yaml` does) or serve the frontend separately with `/api` proxied to the backend.

### Blank page after deploy
Check the browser console and the `/` response. `index.html` references hashed assets under `/assets/…`; confirm the Docker build completed the `npm run build` stage and `/app/static/index.html` exists. CSP blocks third-party scripts by design.

### Development frontend can't reach the API
`npm run dev` proxies `/api` to `http://localhost:5000`. Start the backend on port 5000, or set `VITE_API_BASE_URL` in `frontend/.env` to the backend origin (then configure `CORS_ORIGINS`, cookies and CSRF accordingly).

## Tests / CI

### Backend test import errors
Tests import shared helpers as `from conftest import ...` and `from test_policy import ...`; do not add `backend/tests/__init__.py`. Run `pytest` from `backend/` as configured.

### `pip-audit` flags cryptography
Keep `cryptography>=50,<51` and `pyopenssl>=26.3,<27`; older cryptography 46.x has known advisories, while newer 51.x currently conflicts with `oci`/`pyopenssl` pins. Revisit pins when `oci` and `pyopenssl` support a newer cryptography release.

### Docker build job
CI includes a root Docker image build on Ubuntu. Local Docker is not required for backend/frontend tests. If the `docker-build` job fails, reproduce with `docker build -t multicloud-control-center:ci .`.
