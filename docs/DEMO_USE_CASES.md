# DEMO_USE_CASES.md — Practical Demonstration Scenarios

Status legend: **LIVE** implemented · **DEMO** labelled simulated records only · **PLANNED** future work.
Live provider flows are mock-tested only; no real cloud provisioning has been verified.

## 1. Multi-cloud visibility
- **Problem:** AWS, GCP and OCI resources are spread across separate consoles with different terminology.
- **Workflow:** Connect least-privilege credentials (`/app/providers`) → sync inventory (`/app/instances`) → review Dashboard (`/app`) and Executive Command Center (`/app/executive`).
- **Expected result:** One tenant-scoped view of provider, region, state, machine type and sync timestamps.
- **Engineering benefit:** Faster situational awareness and consistent operational language.
- **Status:** LIVE implementation, DEMO inventory in local walkthrough; live credential sync unverified.

## 2. Cloud infrastructure inventory
- **Problem:** Undocumented or stale resource lists hide drift.
- **Workflow:** Provider adapters normalise instance metadata into `instance_cache`, surfaced in `/app/instances` and Instance detail.
- **Expected result:** Consistent instance schema, explicit `DEMO DATA` badges for simulated rows.
- **Engineering benefit:** Auditable inventory with a single data model.
- **Status:** LIVE (mocked adapter contract tests pass).

## 3. Policy-controlled VM provisioning
- **Problem:** Free-tier experimentation can create billable shapes, disks or public IPs.
- **Workflow:** 10-step wizard (`/app/create`) → `POST /api/instances/plan` → one-time 10-minute confirmation token → `POST /api/instances/confirm` re-evaluates policy → adapter `ensure_allowed` → provider call.
- **Expected result:** Only catalog-allowlisted configurations proceed; public IPs and unknown configurations are blocked with reasons.
- **Engineering benefit:** Fail-closed guardrails plus explicit human confirmation and idempotency keys.
- **Status:** LIVE implementation and tests (`catalog 2026-12-26.1`); real cloud create unverified. The guided demo never invokes plan/confirm.

## 4. Security governance
- **Problem:** Cloud keys in scripts or laptops are hard to protect and audit.
- **Workflow:** Validate credential with provider → encrypt AES-256-GCM bound to `(user_id, provider)` → store ciphertext and sanitized metadata only → scrub details in audit log.
- **Expected result:** No plaintext credential returned or logged; strict tenant isolation.
- **Engineering benefit:** Least-privilege credential handling with reviewable evidence.
- **Status:** LIVE (crypto, credential and isolation tests pass).

## 5. Free-tier and cost governance
- **Problem:** "Free tier" is often mistaken for a zero-cost guarantee.
- **Workflow:** `/app/policy` shows versioned exact allowlists, eligibility checks, disk/count limits, public-IP blocking and residual billing warnings.
- **Expected result:** Decisions of `eligible`, `requires_verification`, `potentially_chargeable` or `blocked` — never a "100% free" claim.
- **Engineering benefit:** Prevents silent upgrades and documents provider billing risks.
- **Status:** LIVE (48 policy tests pass).

## 6. Monitoring and reliability
- **Problem:** Free-tier deployments need clear health signals and diagnosable failures.
- **Workflow:** `/health` liveness, `/ready` and `/api/health` DB readiness, JSON logs with redaction, `X-Request-Id` / `X-Correlation-Id`, in-process metrics, optional Sentry/log drain when configured.
- **Expected result:** Honest health status; external billing/incident/time-saving metrics reported as `UNAVAILABLE` (`null` / `—`).
- **Engineering benefit:** Operational visibility without fabricated numbers.
- **Status:** LIVE (observability tests and production-config E2E pass; optional integrations no-op when unset).

## 7. Audit evidence
- **Problem:** Security and change reviews need traceable decision records.
- **Workflow:** `AuditLogger` records plans, confirmations, blocked requests, credential changes and provider operations with scrubbed details.
- **Expected result:** Tenant-scoped `/app/audit` timeline with outcomes, providers and request context.
- **Engineering benefit:** Evidence for engineering, security and interview discussions.
- **Status:** LIVE (audit tests pass).
