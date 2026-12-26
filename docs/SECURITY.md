# Security

This document describes the security model of MultiCloud Control Center, what is implemented, and the operator responsibilities that remain.

## Threat model summary

| Asset | Threat | Mitigation |
| --- | --- | --- |
| Cloud credentials | Database leak, logs, API responses, cross-tenant reads | AES-256-GCM encryption with server-held master key, AAD binding to user+provider, never returned by API, metadata allowlisting, scrubbers in audit logs, tenant-scoped queries |
| User sessions | Session hijacking, CSRF, fixation, replay | Random 256-bit session tokens stored hashed in DB, HTTP-only cookies, `SameSite` policy, CSRF token required on all mutating `/api/*` requests, server-side revocation on logout |
| OAuth flows | Login CSRF, code interception, open redirects | One-time server-side `state` (10-minute expiry), PKCE for Google, allowlisted `next` paths, verified-email requirement for Google, provider-verified emails for GitHub |
| Provisioning abuse | Accidental spend, policy bypass | Server-side fail-closed policy engine, explicit confirmation token (one-time, 10-minute expiry, re-evaluated at confirm), provider-level rechecks, audit logging, no auto-upgrades |
| Multi-tenant leakage | Accessing another user's credentials, plans, instances, audit logs | Every query filters by `user_id` from the authenticated session; credential ciphertext AAD binds to user; plans and operations include user checks; explicit isolation tests |
| Abuse / brute force | Login or validation flooding | Database-backed fixed-window rate limits on auth, validation and sensitive endpoints; JSON body size limit (64 KB) |
| Secrets in git/logs | Accidental commit or log leakage | Environment-only configuration, production guards, log redaction, `.gitignore`, gitleaks in CI, release branch built from a sanitized tree |

## Authentication

- **Google OAuth**: authorization code flow with PKCE (`S256`) and server-side one-time `state`. Callback requires `email_verified === true` from the userinfo endpoint. Scopes: `openid email profile`.
- **GitHub OAuth**: authorization code flow with server-side one-time `state`. Email is taken from the verified primary email endpoint (or the public email only when verified).
- **Development login**: only available when `DEV_AUTH_ENABLED=true` **and** `APP_ENV` is not `production`. Settings validation raises at startup if production has dev auth enabled. The login page and `/api/auth/me` reflect whether it is active.
- If no OAuth provider is configured in production, no user can sign in through OAuth; the login page states this clearly.

### Sessions

- A random token is generated on login and only its SHA-256 hash is stored in `user_sessions`. The raw token is placed in an HTTP-only cookie; it is not a bearer JWT and cannot be forged without the server-side row.
- Production defaults: `COOKIE_SECURE=true`, `COOKIE_SAMESITE=None` for cross-site flexibility; `SameSite=None` is rejected unless secure cookies are enabled. Single-origin deployments may set `COOKIE_SAMESITE=Lax`.
- Sessions have an expiry (`SESSION_TTL_HOURS`, default 24). Logout marks the session revoked server-side and clears the cookie.
- Session cookies are set with `HttpOnly`, `Secure` in production, `Path=/`, and `SameSite` as configured.
- CSRF: each session has a CSRF token returned by `/api/auth/me` and login responses. The SPA sends it in `X-CSRF-Token` on every POST/PATCH/PUT/DELETE. The server compares it in constant time. For mutating requests it also checks the `Origin` header, when present, against the configured origins and the request host (`origin_not_allowed` otherwise).
- `FLASK_SECRET_KEY` is required configuration validated at startup (startup fails if absent) and assigned as a server-side secret; session revocation does not depend on it because session tokens are random and stored hashed.

### OAuth redirect handling

- `next` is restricted to same-site paths starting with `/` and not `//`.
- Redirect URIs are derived from `GOOGLE_REDIRECT_URI` / `GITHUB_REDIRECT_URI` or `${BACKEND_URL}/api/auth/<provider>/callback` and must match the values registered with the identity provider.

## Credential handling

- Supported credential shapes (strict field allowlist; unknown fields rejected):
  - AWS: `aws_access_key_id`, `aws_secret_access_key`, optional `aws_session_token`.
  - GCP: `service_account_json` (service-account key JSON), optional `project_id`.
  - OCI: `tenancy_ocid`, `user_ocid`, `fingerprint`, `private_key`, `region`, optional `compartment_ocid`, optional `passphrase`.
- Before storing, credentials are validated live with the provider (`sts:GetCallerIdentity` + EC2 for AWS; Compute Engine zone listing for GCP; user/region subscription + compute list for OCI). Validation metadata is sanitized through an allowlist of non-secret keys (e.g. account id, ARN, project id, client email, tenancy/user OCIDs, home region, compartment).
- Encryption: **AES-256-GCM** via `cryptography` with a fresh 96-bit nonce per encryption. The key is derived from `CREDENTIAL_MASTER_KEY` (base64, exactly 32 bytes, validated at startup). Associated data is `user_id|provider`, so ciphertext moved to another user or provider fails authentication.
- The plaintext credential is only decrypted inside a request that needs it (validation, discovery, plan, confirm, lifecycle) and is never serialised into responses, logs or audit details.
- `CredentialCipher` zeros key material only on destruction; process memory is the practical boundary.
- Deleting a credential removes the ciphertext row and clears that provider's cached instances. It does **not** alter cloud resources.
- Rotating `CREDENTIAL_MASTER_KEY` requires reconnecting credentials because existing ciphertext cannot be decrypted with a new key.

## Multi-tenant isolation

- Every table containing tenant data has `user_id`; routes derive the user from the session (`require_auth`), never from request parameters.
- Credential lookups use `(user_id, provider)`; instance cache/detail uses `(user_id, provider, external_id)`; plans are consumed only by the owning user with constant-time token comparison; operations/audit logs filter by `user_id`.
- The single cross-user token (OAuth state) is random, one-time, short-lived and bound to provider.
- Automated tests in `backend/tests/test_isolation.py` verify that a second user cannot read, validate, delete, plan against, confirm, act on, or view audit entries belonging to another user.

## Policy engine security properties

- **Fail closed**: unknown provider, malformed types, missing identifiers, unverifiable image/eligibility/region result in blocking checks.
- **No client trust**: the server re-normalises every spec; UI selections are never trusted. Provider adapters re-check allowlists and call `ensure_allowed(policy_decision)` before SDK calls.
- **Two-phase confirmation**: a plan only yields a one-time token when allowed; confirmation re-evaluates policy with fresh eligibility/usage data and consumes the token atomically.
- **No auto-upgrades or paid fallbacks**: adapters never resize, retry with another type/region or create chargeable dependencies like NAT gateways. Public IP requests are blocked.
- **Audit**: every plan (allowed or blocked), confirmation, blocked request, lifecycle action, credential event and auth event is recorded with secrets scrubbed.

## Rate limiting and input validation

- Pydantic models validate request bodies; identifiers are checked with conservative regexes; JSON bodies are capped at 64 KB.
- Fixed-window rate limits stored in the database (works across workers sharing a DB): login/OAuth callbacks, dev login, credential connect/validate, plan/confirm/actions, demo seeding. Limits return HTTP 429 with `Retry-After`.
- Provider error messages are normalised to avoid leaking credentials or internals; unexpected exceptions return a generic 500 with a request id.

## Transport and browser security

- HTTPS is required in production; cookies are marked `Secure` by default and HSTS is emitted when `COOKIE_SECURE=true`.
- Security headers set on every response: `Content-Security-Policy` (self-only scripts/styles/connections, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`.
- CORS is disabled except for explicitly configured `CORS_ORIGINS`; credentials are only allowed for those origins.
- API responses use `Cache-Control: no-store`; SPA `index.html` is no-store while hashed assets are immutable.
- `ProxyFix` trusts one proxy hop (`TRUST_PROXY=true`) so client IP and scheme are correct behind Render. Only deploy behind a trusted reverse proxy when `TRUST_PROXY` is enabled.

## Secrets and repository hygiene

- Configuration comes only from environment variables; `.env*` files are git-ignored.
- Production startup fails fast if `FLASK_SECRET_KEY`, `CREDENTIAL_MASTER_KEY` (invalid encoding/length) or `DATABASE_URL` is missing, or if `DEV_AUTH_ENABLED` is on.
- This release branch is an independent orphan branch built from a sanitized tree. Legacy Terraform state, deployment logs, config dumps, PDFs, old screenshots and local checkpoint documents are not included in its tree or history. **If any legacy artifacts ever contained real cloud keys, rotate/delete those keys in the provider consoles** - excluding them from this branch does not remove them from older local branches or backups.
- CI runs `gitleaks` secret scanning, `pip-audit` on backend requirements and `npm audit --omit=dev --audit-level=high` on the frontend.
- No Terraform, EKS/Kubernetes deployment or infrastructure-provisioning actions are performed by the app, Dockerfile, Compose file or Render blueprint.

## Known limitations / operator responsibilities

- Rate limiting uses the application database; very high traffic or distributed attacks should be handled at the platform/edge layer.
- CSP allows `style-src 'unsafe-inline'` for React inline style attributes; scripts are self-only. If stricter CSP is required, refactor inline styles and drop it.
- GitHub OAuth does not require a verified email if the account has no verified primary email (login is rejected with an error).
- The master key is held in process environment; use a platform secret store (Render environment variables) and restrict dashboard access.
- Rotating `FLASK_SECRET_KEY` is safe operationally; to revoke all active sessions immediately, update/delete rows in `user_sessions` (or have users sign out).
- Users are responsible for the least-privilege scope of credentials they create; see the provider setup guides.
