# Security Review - Showcase Revision

**Review date:** 2026-12-31
**Scope:** local revision on branch `feature/public-showcase` based on commit `1f47ac4` (password auth, public showcase, monitoring/telemetry, five-agent AI, roadmap API, frontend pages/tests).
**Method:** source inspection, automated tests (backend + frontend + browser E2E), registry/roadmap evidence checks, and targeted grep for secrets/raw HTML injection patterns. No penetration test, external audit or live production test was performed for this revision.

## 1. Authentication and sessions

| Control | Evidence |
| --- | --- |
| Email/password hashing uses scrypt with per-password salt and constant-time comparison | `backend/app/auth/passwords.py`, `backend/tests/test_public_auth.py` |
| Verification and reset tokens stored hashed, single-use and expiring | `test_verification_email_flow_single_use_and_hashed_token`, `test_password_reset_flow_revokes_sessions_and_rotates_password` |
| Password reset revokes existing sessions | `test_password_reset_flow_revokes_sessions_and_rotates_password` |
| Duplicate/common/reserved addresses and weak-passwords rejected | `test_register_validation_duplicate_reserved_and_common_passwords` |
| Register/forgot-password require allowed Origin | `test_register_and_forgot_password_require_allowed_origin` |
| Registration/login rate-limited when enabled | `test_registration_and_login_are_rate_limited_when_enabled` |
| Showcase account cannot password-login or reset password | `test_showcase_account_cannot_password_login_or_reset` |
| Existing OAuth/dev-login session, CSRF and rate-limit protections retained | `backend/tests/test_auth.py` |
| SMTP delivery failure is reported, never faked as sent | `test_email_delivery_failure_is_reported_not_faked` |
| SMTP unconfigured limitations are explicit | `test_email_unconfigured_limitations_are_explicit` |

Known limitation: outbound verification/reset email requires operator SMTP configuration (`SMTP_HOST`, `EMAIL_FROM`, etc.). Without it, tokens are still created/validated in tests but users are not sent mail; the API reports delivery-unconfigured status instead of claiming delivery.

## 2. Showcase read-only isolation

- Shared showcase tenant is server-enforced read-only in `require_auth`; the only allowed mutations are `/api/auth/logout` and stateless `/api/agent/ask`.
- Verified by `backend/tests/test_showcase.py` and `test_showcase_can_ask_statelessly_but_cannot_persist_chat_or_approvals` (persisted chat returns `403 showcase_read_only`).
- Showcase rows are flagged `is_demo=true`; no cloud credentials exist for the showcase tenant.
- Showcase login endpoint is disabled unless `SHOWCASE_MODE_ENABLED=true`.

## 3. AI agent safety

| Risk | Control | Test |
| --- | --- | --- |
| Prompt injection / system-prompt disclosure | Deterministic detector; refused response with `prompt_injection_attempt` blocked reason | `test_prompt_injection_refused_and_secrets_redacted` |
| Secret leakage in prompts/storage/responses | Secret-like input detected and redacted; never stored in `agent_messages` | `test_prompt_injection_refused_and_secrets_redacted`, `test_secret_never_persisted_in_agent_messages` |
| Cross-tenant conversation access | Conversation queries scoped by user; another tenant gets 404 | `test_conversation_persists_isolated_exportable_and_redacts_secret` |
| Cross-tenant approval access/decision | Approval queries scoped by user; another tenant gets 404 and sees empty list | `test_approvals_are_isolated_between_tenants` |
| Consequential action without approval | Pending/rejected cannot execute; decision only once; execution needs `confirm: true` | `test_approval_workflow_binds_status_and_audit` |
| Unrestricted shell/SQL/cloud mutation | Only allowlisted read-only probes; mutating tool calls recorded as not executed; isolated runner disabled by default and blocked in production | `test_agent_never_reports_fake_deployment_or_tool_execution` |
| Fake success/deployment claims | Proposal status explicitly `proposed_not_implemented`; `deployed: false`; blocked runner returns blocked | `test_agent_never_reports_fake_deployment_or_tool_execution`, `test_approval_workflow_binds_status_and_audit` |
| Audit visibility | Approval request/decision/execution written to tenant audit log | `test_approval_workflow_binds_status_and_audit` |
| Unauthenticated agent access | All agent endpoints except public `/api/roadmap` require auth | `test_agent_requires_authentication` |
| Optional LLM provider failure | Falls back to local deterministic answer; no exception/secret leak | `test_optional_llm_failure_falls_back_to_local_engine` |

LLM output is treated as untrusted text; the frontend renders answers as plain text (no `dangerouslySetInnerHTML` usage in the agent/roadmap pages). Optional LLM base URL/host handling and output length are bounded in `backend/app/agent/llm.py`.

## 4. Monitoring and telemetry privacy

- Request telemetry stores aggregate route templates, status counts and latency histograms only; no bodies, query strings, IP addresses, cookies or user IDs.
- Probe routes are excluded.
- Monitoring endpoints require authentication; the showcase tenant can read aggregate data only.
- Coverage and incident payloads disclose unavailable/unconfigured sources instead of inventing data.
- Verified by `backend/tests/test_monitoring.py` (13 tests).

## 5. Public roadmap data

- `GET /api/roadmap` is unauthenticated and returns only non-secret capability metadata, counts and test-file evidence labels. It never returns environment values, database URLs, tokens or user data.
- Verified by `test_public_roadmap_is_evidence_derived_and_uses_required_vocabulary`.

## 6. Frontend

- Agent and Monitoring pages replaced earlier timeout-simulated stubs with real authenticated API calls; tests assert actual requests/responses and no simulated metric values.
- Auth pages (login/register/forgot/reset/verify) use the shared `apiFetch` wrapper with CSRF/origin handling.
- Frontend unit/component tests and Playwright E2E cover login/logout, navigation guards, create-instance wizard, executive center, demo page, agent page, monitoring page and production-configuration rendering.

## 7. Residual risks and open items

1. **Production not verified for this revision.** The live Render service still serves `1f47ac4`; this revision is committed locally but unpushed and undeployed. Live auth, OAuth, SMTP, showcase mode, migrations `0002`/`0003` and PostgreSQL persistence must be verified after an authorized deploy.
2. **Failed Render deployment `dep-dcnri0mk1f9s739rcv3g`** could not be diagnosed from build logs (no Render API credentials). The repository root `Dockerfile` correctly copies `backend/requirements.txt` and the failed root-requirements reference is not present here; the failure likely came from a different repository/commit context. Root cause remains unproven.
3. **Optional integrations disabled:** Sentry, log drain, optional LLM, SMTP and external alerting are not configured. Production behavior of those paths is unverified live.
4. **No distributed tracing or external uptime paging.**
5. **Cloud provider adapters** are tested only with mocked SDKs; live AWS/GCP/OCI credential validation and lifecycle calls are unverified in this review.
6. **`.gitattributes`** and legacy artifacts from the old repository are not part of this branch; keep the public showcase repository free of legacy history/artifacts.
7. **No secret was found in the changed files during targeted scans**, but a full repository gitleaks scan should be rerun before any push/release and is recorded in `docs/TEST_RESULTS.md` only if actually executed.

## 8. Pre-push checklist

- [ ] Review diff on `feature/public-showcase` and commit intentionally.
- [ ] Rerun backend tests, ruff, frontend typecheck/tests/build and Playwright E2E.
- [ ] Rerun secret scan (gitleaks) on the staged tree.
- [ ] Confirm no `.env`, venv, node_modules, dist, DB or screenshot artifacts are staged.
- [ ] Obtain explicit authorization before pushing to `showcase` or deploying to Render.
- [ ] After deploy, run migrations and verify `/api/health`, `/api/roadmap`, `/api/auth/me`, password auth, agent endpoints and monitoring overview against production.
