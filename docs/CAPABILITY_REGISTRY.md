# Capability Registry

**Last verified:** 2026-12-31
**Runtime source of truth:** `backend/app/agent/registry.py` exposed by `GET /api/agent/capabilities` (authenticated) and summarized by `GET /api/roadmap` (public, non-secret).
**Frontend views:** `/app/agent` -> Capability registry tab; `/app/ai-roadmap` -> evidence-derived roadmap table.

## Fields exposed per capability

- `id`, `name`, `category`, `description`
- `implementation_status`: `implemented` | `partial` | `missing`
- `roadmap_status`: required evidence vocabulary - `IMPLEMENTED AND VERIFIED`, `IMPLEMENTED BUT UNVERIFIED`, `PARTIALLY IMPLEMENTED`, `PLANNED`, `BLOCKED`, `UNAVAILABLE`
- `configuration_status`, `configuration_detail`, `operational_status` (computed at request time from server settings and live runtime probes)
- `source_files`, `config_keys`, `dependencies`
- `test_files`, `test_evidence` (counts from the generated repository snapshot)
- `security_implications`, `cost_implications`, `limitations`, `notes`
- `last_verification_date`

## Derivation rules

- `missing` + zero-cost-impossible -> `BLOCKED`; other missing capabilities -> `PLANNED`.
- `partial` -> `PARTIALLY IMPLEMENTED`.
- `implemented` with referenced test file definitions -> `IMPLEMENTED AND VERIFIED`.
- `implemented` but only mocked/live-unverified (AWS/GCP/OCI adapters, disabled isolated runner, optional LLM provider path) or with no test evidence -> `IMPLEMENTED BUT UNVERIFIED`.
- Configuration is reported separately (e.g. Sentry/log drain/LLM `not_configured` does not make tested no-op behavior unverified; live operation still requires operator configuration).

## Current matrix (33 capabilities, configuration probed in a test-equivalent local environment)

| Capability id | Name | Category | Evidence-derived status | Local configuration probe |
| --- | --- | --- | --- | --- |
| `google-oauth-signin` | Google OAuth sign-in | authentication | IMPLEMENTED AND VERIFIED | not_configured |
| `github-oauth-signin` | GitHub OAuth sign-in | authentication | IMPLEMENTED AND VERIFIED | not_configured |
| `dev-login` | Development sign-in (non-production only) | authentication | IMPLEMENTED AND VERIFIED | configured |
| `email-password-auth` | Email/password registration, verification and reset | authentication | IMPLEMENTED AND VERIFIED | not_configured (SMTP delivery) |
| `sessions-csrf-ratelimit` | Server-side sessions, CSRF protection and DB-backed rate limiting | security | IMPLEMENTED AND VERIFIED | not_required |
| `showcase-readonly-mode` | Public read-only showcase workspace | demo | IMPLEMENTED AND VERIFIED | configured |
| `encrypted-credential-vault` | AES-256-GCM encrypted credential vault | security | IMPLEMENTED AND VERIFIED | configured |
| `aws-ec2-adapter` | AWS EC2 provider adapter | cloud-provider | IMPLEMENTED BUT UNVERIFIED | not_required |
| `gcp-compute-adapter` | Google Compute Engine provider adapter | cloud-provider | IMPLEMENTED BUT UNVERIFIED | not_required |
| `oci-compute-adapter` | Oracle Cloud Infrastructure Compute adapter | cloud-provider | IMPLEMENTED BUT UNVERIFIED | not_required |
| `free-tier-policy-engine` | Central fail-closed free-tier policy engine | governance | IMPLEMENTED AND VERIFIED | not_required |
| `two-phase-provisioning` | Two-phase confirmation-token provisioning | cloud-operations | IMPLEMENTED AND VERIFIED | not_required |
| `guarded-lifecycle-actions` | Guarded lifecycle actions (start/reboot/stop/terminate) | cloud-operations | IMPLEMENTED AND VERIFIED | not_required |
| `demo-mode` | Clearly labelled demo mode | demo | IMPLEMENTED AND VERIFIED | configured |
| `audit-trail` | Tenant-scoped audit trail | governance | IMPLEMENTED AND VERIFIED | not_required |
| `executive-command-center` | Executive Command Center | reporting | IMPLEMENTED AND VERIFIED | not_required |
| `health-readiness-probes` | Liveness and readiness probes | operations | IMPLEMENTED AND VERIFIED | not_required |
| `inprocess-request-metrics` | In-process request metrics registry | observability | IMPLEMENTED AND VERIFIED | not_required |
| `persisted-monitoring-and-incidents` | Persisted monitoring telemetry, incident detection and overview | observability | IMPLEMENTED AND VERIFIED | not_required |
| `optional-sentry-error-reporting` | Optional Sentry error reporting | observability | IMPLEMENTED AND VERIFIED | not_configured |
| `optional-log-drain` | Optional asynchronous log drain | observability | IMPLEMENTED AND VERIFIED | not_configured |
| `distributed-tracing` | Distributed tracing (OpenTelemetry spans + trace export) | observability | PLANNED | not_implemented |
| `external-alerting-and-uptime` | External uptime monitoring and alerting/paging | observability | PLANNED | not_implemented |
| `billing-and-cloud-spend-integration` | Cloud billing / real spend integration | cost | PLANNED | not_implemented |
| `high-availability-sla` | Always-on high availability / multi-region SLA | infrastructure | BLOCKED | not_implemented |
| `ai-intelligence-agent-core` | AI Intelligence agent core (local deterministic engine) | ai-agent | IMPLEMENTED AND VERIFIED | configured |
| `agent-optional-llm-provider` | Optional OpenAI-compatible LLM phrasing provider | ai-agent | IMPLEMENTED BUT UNVERIFIED | not_configured |
| `agent-approval-workflow` | Agent approval workflow and audit trail | ai-agent | IMPLEMENTED AND VERIFIED | not_required |
| `agent-isolated-code-execution` | Agent isolated implementation runner (local only, disabled by default) | ai-agent | IMPLEMENTED BUT UNVERIFIED | disabled |
| `agent-cost-intelligence` | Cost Intelligence agent | ai-agent | IMPLEMENTED AND VERIFIED | not_required |
| `agent-capability-registry` | Capability registry and matrix | ai-agent | IMPLEMENTED AND VERIFIED | not_required |
| `agent-interview-coach` | Interview Coach agent | ai-agent | IMPLEMENTED AND VERIFIED | not_required |
| `agent-searchable-faq` | Searchable FAQ knowledge centre | ai-agent | IMPLEMENTED AND VERIFIED | not_required |

## Summary

| Status | Count |
| --- | --- |
| IMPLEMENTED AND VERIFIED | 24 |
| IMPLEMENTED BUT UNVERIFIED | 5 |
| PARTIALLY IMPLEMENTED | 0 |
| PLANNED | 3 |
| BLOCKED | 1 |
| UNAVAILABLE | 0 |

## Honest boundaries

- Cloud provider adapters are exercised by mocked SDK/fake-provider tests only; no real AWS, GCP or OCI account is connected or verified.
- Production configuration (Render env vars, Supabase, live OAuth/SMTP) differs from the local probe environment; runtime `configuration_status` must be read from the deployed `/api/agent/capabilities`/`/api/roadmap` endpoints.
- `test_evidence` counts come from the generated snapshot; refresh it with `python backend/scripts/build_agent_knowledge.py` after changing tests, docs or the registry.
