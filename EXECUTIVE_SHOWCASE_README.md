# MultiCloud Control Center - Executive Showcase

**Repository:** `https://github.com/shravan2omkar/MultiCloudApp-Showcase`
**Production URL (existing service, older revision at last check):** `https://multicloud-control-center.onrender.com`
**Active development branch:** `feature/public-showcase`
**Current status:** implementation and local verification complete; **committed locally on `feature/public-showcase`, not pushed, not deployed**. See `DEPLOYMENT_STATUS.md`.

## What this is

MultiCloud Control Center is a free-tier-first control plane for AWS EC2, Google Compute Engine and Oracle Cloud Infrastructure Compute, extended with:

- **Executive Command Center** - seven sections with strict `LIVE` / `DEMO` / `UNAVAILABLE` data-basis labels.
- **Multi-cloud governance** - fail-closed free-tier policy engine, two-phase confirmation tokens, AES-256-GCM credential vault, tenant-scoped audit trail.
- **Public showcase** - read-only guest workspace (`SHOWCASE_MODE_ENABLED`), guided Demo & Architecture page, read-only showcase login.
- **Email/password authentication** - registration, email verification, password reset, session revocation and explicit SMTP-unconfigured reporting.
- **Monitoring & Incident Detection** - persisted aggregate request telemetry, latency percentiles, database/auth/resource panels, deterministic incident detection and recovery verification, coverage labels for unavailable signals.
- **MultiCloudApp Intelligence** - five specialized agents (Knowledge, Operations, Engineering, Cost Intelligence, Interview Coach) on a shared deterministic engine, optional LLM phrasing (disabled by default), searchable FAQ, capability registry, dated cost research, approval workflow, audit logging and evidence-derived AI roadmap.

## Honest status summary

| Capability | Status |
| --- | --- |
| Core control plane, policy engine, vault, audit, executive dashboard | Implemented; covered by backend/frontend tests |
| Password auth, showcase mode, monitoring, five-agent console, evidence-derived roadmap | Implemented in this revision; covered by tests; **not deployed/verified in production** |
| AWS/GCP/OCI live connectivity | Implemented adapters, mocked tests only; no real cloud account verified |
| Optional SMTP, Sentry, log drain, LLM provider | Implemented, disabled/unconfigured by default; not verified live |
| Distributed tracing, external uptime alerting/paging, cloud billing integration | Not implemented (PLANNED) |
| Always-on multi-region SLA | Blocked by zero-cost single free Render instance |

## Without a paid AI provider

Open `/app/agent` after signing in (use the read-only showcase workspace when enabled). With no LLM configured the UI displays:

> Knowledge and rule-based assistance active. Generative AI provider not configured.

The five agents still answer from the bundled repository snapshot, capability registry, FAQ, dated cost research and live read-only probes. Answers include sources, tool calls, confidence, blocked safety reasons and a disclaimer. Consequential requests become approval proposals; nothing is deployed, merged, pushed or purchased.

## Key routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/` | Public | Landing page |
| `/app/demo` | Public | Guided Demo & Architecture; presentation downloads |
| `/app/ai-roadmap` | Public | Evidence-derived AI roadmap from `GET /api/roadmap` |
| `/login`, `/register`, `/forgot-password`, `/reset-password`, `/verify-email` | Public | Authentication flows |
| `/app` | Authenticated | Dashboard |
| `/app/executive` | Authenticated | Executive Command Center |
| `/app/providers`, `/app/instances`, `/app/policy`, `/app/audit` | Authenticated | Core control plane |
| `/app/agent` | Authenticated | MultiCloudApp Intelligence console |
| `/app/monitoring` | Authenticated | Monitoring & Incident Detection |

## Verification (local, 2027-01-02)

- Backend: **211 tests passed**; ruff **all checks passed**.
- Frontend: typecheck passed; **30 tests passed**; production build succeeded.
- Playwright E2E: **6 passed** (dev + production-configuration servers).
- Knowledge snapshot regenerated: 33 capabilities, 27 docs, 64 routes, 19 tables, 24 FAQ entries.
- Not run: Docker build (Docker unavailable), gitleaks (not installed), production deploy/live verification.

Full details: `docs/TEST_RESULTS.md`, `docs/SECURITY_REVIEW.md`, `docs/AI_ROADMAP.md`, `docs/CAPABILITY_REGISTRY.md`.

## Run locally

```powershell
# Backend (from repo root)
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m flask --app wsgi:app run --port 5000

# Frontend (separate terminal)
cd frontend
npm ci
npm run dev
```

Use only synthetic/demo credentials locally. Never commit `.env`, API keys, database URLs or real cloud credentials.

## Documentation map

- Product and setup: `README.md`, `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/DEMO_SCRIPT.md`, `docs/DEMO_USE_CASES.md`
- Deployment: `DEPLOYMENT_STATUS.md`, `docs/RENDER_DEPLOYMENT.md`, `docs/DEPLOYMENT_GUIDE.md`, `docs/FREE_TIER_POLICY.md`
- Monitoring: `docs/MONITORING_GUIDE.md`
- AI platform: `docs/AI_ARCHITECTURE.md`, `docs/AI_AGENT_REGISTRY.md`, `docs/AI_ROADMAP.md`, `docs/CAPABILITY_REGISTRY.md`
- Security and evidence: `docs/SECURITY_REVIEW.md`, `docs/TEST_RESULTS.md`, `PROJECT_STATE.md`
- Delivery and launch: `FINAL_DELIVERY_REPORT.md`, `LINKEDIN_LAUNCH.md`

## Safety and authorization boundaries

- Budget is strictly zero: no paid infrastructure, AI APIs, database/hosting upgrades, paid monitoring or domains.
- Public showcase is read-only; no cloud credentials exist for it.
- Do not push to the old `origin` repository (`MultiCloudApp`); deliver only via the approved showcase repository.
- Pushing, deploying to Render, configuring OAuth/SMTP/Supabase and publishing LinkedIn content each require explicit approval.
