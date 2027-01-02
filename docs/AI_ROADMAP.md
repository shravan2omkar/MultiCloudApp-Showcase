# AI Roadmap - Evidence-Derived Status

**Last verified:** 2026-12-31
**Source of truth at runtime:** `GET /api/roadmap` (implemented in `backend/app/agent/registry.py`), rendered by `frontend/src/pages/AiRoadmapPage.tsx`.
**Derivation rule:** status is computed from registry implementation status plus bundled test-snapshot counts. It is not a hand-maintained "done" list. A capability is only `IMPLEMENTED AND VERIFIED` when its status is `implemented` and at least one referenced test file has test definitions in the snapshot. Mocked-only cloud adapters, the disabled isolated runner and the optional LLM provider path remain `IMPLEMENTED BUT UNVERIFIED`.

## Status vocabulary

`IMPLEMENTED AND VERIFIED`, `IMPLEMENTED BUT UNVERIFIED`, `PARTIALLY IMPLEMENTED`, `PLANNED`, `BLOCKED`, `UNAVAILABLE`.

## Current derived counts (33 capabilities)

| Status | Count | Meaning here |
| --- | --- | --- |
| IMPLEMENTED AND VERIFIED | 24 | Code exists and referenced repository tests exist and pass locally |
| IMPLEMENTED BUT UNVERIFIED | 5 | AWS/GCP/OCI adapters (mocked tests only, no live account), isolated code execution (disabled by default, blocked in production), optional LLM provider (failure fallback tested, no live provider call verified) |
| PARTIALLY IMPLEMENTED | 0 | - |
| PLANNED | 3 | Distributed tracing, external alerting/uptime, cloud billing/spend integration |
| BLOCKED | 1 | Always-on multi-region high-availability SLA cannot be met on the zero-cost single free Render instance |
| UNAVAILABLE | 0 | - |

Configuration status is reported separately per capability (for example Sentry/log drain/LLM `not_configured`, showcase mode `configured`, OAuth `not_configured` in a local test environment).

## Phases

| Phase | Milestone | Derived status | Evidence |
| --- | --- | --- | --- |
| 1 | AI interface and deterministic engine | IMPLEMENTED AND VERIFIED | Agent core backend + Agent page + tests |
| 2 | Knowledge Agent | IMPLEMENTED AND VERIFIED | Grounded retrieval, FAQ, citations, tests |
| 3 | Operations Agent | IMPLEMENTED AND VERIFIED | Read-only probes, monitoring overview/incidents, tests |
| 4 | Engineering Agent | IMPLEMENTED AND VERIFIED | Registry gap analysis, proposals, approval workflow, tests |
| 5 | Cost Intelligence Agent | IMPLEMENTED AND VERIFIED | Dated cost snapshot classifications, tests |
| 6 | Interview Coach Agent | IMPLEMENTED AND VERIFIED | Grounded interview narratives, tests |
| 7 | Human-approved agentic workflows | IMPLEMENTED BUT UNVERIFIED | Approval/audit tested; actual isolated code execution is disabled by default and blocked in production |

Phase 7 is intentionally **not** marked verified: the safety gate works, but end-to-end execution has not been proven in production and is not enabled there.

## Not implemented / planned

- **Distributed tracing (OpenTelemetry spans + export):** PLANNED. No tracing SDK, instrumentation or exporter is installed.
- **External uptime checks, alerting and paging:** PLANNED. Monitoring reports alert transport as not configured; no pager/email/webhook transport is implemented.
- **Cloud billing / real spend integration:** PLANNED. Cost answers use dated static research and never call provider billing APIs.
- **High-availability multi-region SLA:** BLOCKED under the zero-budget constraint (single free Render service; free instance spin-down).

## Optional configuration (implemented, disabled by default)

- Sentry error reporting (`SENTRY_DSN`) - implemented and tested with no-op behavior.
- Log drain (`LOG_DRAIN_URL`, `LOG_DRAIN_TOKEN`) - implemented and tested with bounded async buffer.
- Optional LLM phrasing (`AGENT_LLM_ENABLED`, provider/base URL/model) - implemented with fail-closed fallback; not verified against a live provider.
- SMTP delivery for password verification/reset - implemented and tested with explicit "not configured" reporting; no mail provider is bundled.

## Evidence baseline

Local verification on branch `feature/public-showcase` (local commit based on `1f47ac4`, not pushed/deployed):

- Backend: `pytest` -> 211 tests passed; `ruff check app tests` -> all checks passed.
- Frontend: `npm run typecheck` passed; `npm test -- --run` -> 6 files, 30 tests passed; `npm run build` passed.
- Browser E2E: Playwright -> 6 passed (dev + production-configuration servers).
- Production/Render verification of this revision: not performed; this branch is committed locally but unpushed and undeployed. Existing live service on `1f47ac4` was checked on 2027-01-02 and returned `ready: true` after a cold-start timeout; see `docs/TEST_RESULTS.md`.

See `docs/TEST_RESULTS.md` for commands and exact results, and `docs/CAPABILITY_REGISTRY.md` for the full capability matrix.
