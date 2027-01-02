# Test Results - Showcase Revision

**Date:** 2027-01-02 (local workstation, Windows)
**Branch/worktree:** `feature/public-showcase` in `showcase-demo-worktree`, based on commit `1f47ac4` with local commit prepared (not pushed/deployed).
**Verdict:** all executed local checks pass. Production deployment and live cloud flows are **not** verified by these local checks.

## Commands and results

| Check | Command (run from) | Result |
| --- | --- | --- |
| Backend test suite | `python -m pytest -q --basetemp <temp>` (`backend/`, using existing venv) | **211 tests passed** (0 failed) |
| Backend lint | `python -m ruff check app tests` (`backend/`) | **All checks passed** |
| Frontend typecheck | `npm run typecheck` (`frontend/`) | **passed** (tsc --noEmit, no errors) |
| Frontend unit/component tests | `npm test -- --run` (`frontend/`) | **6 files, 30 tests passed** |
| Frontend production build | `npm run build` (`frontend/`) | **built** (Vite, 69 modules transformed; `dist/index.html`, CSS, JS) |
| Browser E2E | `npx playwright test --reporter=line` (`frontend/`, `E2E_PYTHON` pointing at existing backend venv) | **6 tests passed** (Chromium; dev server on 5055 and production-configuration server on 5056) |
| Knowledge snapshot regeneration | `python scripts/build_agent_knowledge.py` (`backend/`) | wrote `knowledge_snapshot.json` (313,759 bytes): 27 docs, 64 routes, 19 tables, 65 config entries, 33 capabilities, 24 FAQ entries |
| Secret scan (gitleaks) | `gitleaks dir . --config .gitleaks.toml --no-banner --redact` | **Passed after allowlisting public test fixture** `correct-horse-battery-staple-42` (initial run flagged it as `generic-api-key` in `test_monitoring.py` and `test_public_auth.py`, which caused the first GitHub CI run to fail; gitleaks v8.30.1) |
| Targeted secret scan (custom regex) | Python scan of working tree for key/private-key/token patterns and `.env` files | **No real secrets found**; matches were documented placeholders, test fixture `AKIAIOSFODNN7EXAMPLE`, and snapshot copies of docs |
| Alembic migration chain (temporary SQLite) | `alembic upgrade head` with `DATABASE_URL=sqlite+pysqlite:///...` | **Applied cleanly**: `0001 -> 0002 -> 0003`, 20 tables including agent/telemetry/product tables, `alembic_version=0003_public_product_platform` |
| Docker build | `docker build` | **Not run** - Docker is not installed on this workstation |
| Production / Render verification | `GET https://multicloud-control-center.onrender.com/{,api/health,ready,login,app/demo,api/auth/me}` | **Not verified for this revision** (undeployed). Existing `1f47ac4` service checked on 2027-01-02: initial `GET /` timed out at 30s; `/api/health` and `/ready` then returned HTTP 200 with `release: 1f47ac4`, `ready: true`, database/schema ok, `uptime_seconds` ~48-51s; later `/`, `/login`, `/app/demo`, `/api/auth/me` returned HTTP 200. Strongest evidence is free-tier cold start/restart; Render logs unavailable without credentials. |

Note: the knowledge-snapshot script logs a non-fatal `Could not record deployment start event (OperationalError)` when run outside a configured database; it still wrote the snapshot successfully. That message is from the local script environment, not a test failure.

## Covered areas

- **Backend (211 tests):** auth/OAuth/dev login/sessions/CSRF/rate limits; password registration/login/verification/reset and delivery failure reporting; showcase read-only enforcement; tenant isolation; credential vault; AWS/GCP/OCI provider adapters (mocked SDKs); free-tier policy engine; two-phase provisioning and lifecycle actions; demo mode; audit log; Executive Command Center; health/readiness; in-process metrics; Sentry/log-drain behavior (disabled by default); monitoring telemetry persistence, incident detection/recovery and database probe failure handling; five-agent routing, grounded capabilities/FAQ/costs, conversation persistence/export/tenant isolation, prompt-injection refusal, secret redaction, approval workflow/audit, read-only tool policy, optional LLM fallback; public evidence-derived roadmap API.
- **Frontend (30 tests):** landing/auth/dev login; create-instance wizard with policy/confirmation; executive overview data-basis behavior; demo & architecture page and guided demo; AI roadmap page with mocked `/api/roadmap`; Agent page real `/api/agent/status`, `/api/agent/chat`, `/api/agent/capabilities` calls and fallback banner; Monitoring page real `/api/monitoring/overview` rendering and unavailable boundaries; API/format helpers.
- **Playwright E2E (6 tests):** landing/navigation/auth guard/dev login/logout; protected navigation; create-instance wizard flow and cleanup; executive page; production configuration hides dev sign-in and serves secure localhost health/readiness contracts; additional app flows as defined in `frontend/e2e/`.

## Not covered / unverified

- Real AWS, GCP or OCI API connectivity (adapters tested with mocks only).
- Live SMTP email delivery (tests mock delivery; SMTP not configured locally).
- Live Google/GitHub OAuth in this environment.
- Live optional LLM provider call (only failure/fallback path is tested).
- PostgreSQL migrations `0002_agent_intelligence` and `0003_public_product_platform` against the production Supabase database (only SQLite/local tests were run here).
- Render deployment, production environment variables, custom domain/TLS, spin-down behavior and browser verification against the live host for this revision.
- Docker image build (Docker unavailable locally; CI workflow defines `docker-build`).

## Notes on test environment quirks

- The default Windows pytest temp directory had a permission error; tests were run with an explicit `--basetemp` under `C:\Users\shrav\AppData\Local\Temp\opencode\...`.
- The existing backend virtualenv was reused from `showcase-worktree`; no new production dependency was added for tests.
