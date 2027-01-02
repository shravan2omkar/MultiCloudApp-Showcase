"""Searchable FAQ knowledge centre.

Every entry is grounded in the repository (source files and docs) and is folded
into the generated knowledge snapshot. The agent's FAQ search and chat answers
use this same verified data, so answers stay consistent across the chat and
the FAQ view.
"""

from __future__ import annotations

from typing import Any

FAQ_CATEGORIES: tuple[str, ...] = (
    "Getting started",
    "Architecture",
    "Stack",
    "Integrations",
    "Database",
    "Deployment",
    "Monitoring",
    "Security",
    "Troubleshooting",
    "Costs",
    "Limitations",
    "Roadmap",
)

FAQ_ENTRIES: tuple[dict[str, Any], ...] = (
    # ------------------------------------------------------------ Getting started
    {
        "id": "faq-getting-started-signin",
        "category": "Getting started",
        "question": "How do I sign in and explore the app?",
        "answer": (
            "Sign-in options are email/password (self-service registration and password reset), Google OAuth, "
            "GitHub OAuth, the local development sign-in (DEV_AUTH_ENABLED=true, never in production) and - when "
            "SHOWCASE_MODE_ENABLED=true - the read-only public showcase workspace. After signing in you land on /app (Dashboard). "
            "From the sidebar open Executive Command Center, Providers, Instances, Create instance, "
            "Free-tier policy, Audit logs, AI Intelligence, Help & docs and Settings. In the showcase "
            "workspace all changes are server-side blocked; only reading and asking the agent are allowed."
        ),
        "sources": [
            "backend/app/auth/routes.py",
            "frontend/src/pages/Login.tsx",
            "backend/app/services/showcase.py",
            "frontend/src/components/Layout.tsx",
        ],
        "capabilities": ["google-oauth-signin", "github-oauth-signin", "dev-login", "showcase-readonly-mode"],
        "follow_ups": [
            "What can I do in the read-only showcase workspace?",
            "How do I connect a cloud provider?",
            "Explain the complete architecture.",
        ],
    },
    {
        "id": "faq-getting-started-connect-provider",
        "category": "Getting started",
        "question": "How do I connect AWS, GCP or OCI credentials?",
        "answer": (
            "Open Providers (/app/providers), choose a provider and submit the least-privilege "
            "credentials (AWS access key ID + secret access key; GCP service-account JSON; OCI "
            "tenancy/user/fingerprint/private key). The server validates the credential with the "
            "provider SDK, encrypts it with AES-256-GCM (AAD bound to user+provider) and stores only "
            "sanitized metadata for display. The plaintext secret is never returned or logged. "
            "SETUP guides in docs/ describe the exact IAM permissions. This has not been exercised "
            "against live cloud accounts in the verification environment - the adapters are tested "
            "with mocked SDKs."
        ),
        "sources": [
            "backend/app/services/credentials.py",
            "backend/app/routes/credentials.py",
            "frontend/src/pages/Providers.tsx",
            "docs/AWS_SETUP.md",
            "docs/GCP_SETUP.md",
            "docs/OCI_SETUP.md",
        ],
        "capabilities": ["encrypted-credential-vault", "aws-ec2-adapter", "gcp-compute-adapter", "oci-compute-adapter"],
        "follow_ups": [
            "How are my cloud credentials protected?",
            "Which AWS regions are allowed?",
            "Can I test without a real cloud account?",
        ],
    },
    # ------------------------------------------------------------ Architecture
    {
        "id": "faq-architecture-overview",
        "category": "Architecture",
        "question": "What is the high-level architecture of MultiCloud Control Center?",
        "answer": (
            "It is a single-origin web application: a React 19 + Vite SPA served by a Flask 3 API "
            "(Gunicorn) with PostgreSQL via SQLAlchemy 2 and Alembic. The Flask app factory "
            "(backend/app/__init__.py) registers auth, credentials, providers, instances, meta, "
            "executive, health and agent blueprints plus SPA routes. A deterministic free-tier policy "
            "engine sits in front of three provider adapters (AWS boto3, GCP google-cloud-compute, "
            "OCI SDK). The AI Intelligence agent adds a local knowledge/FAQ/registry engine, audited "
            "read-only tools, an approval workflow and an optional OpenAI-compatible phrasing layer. "
            "The deployment is one free Render Docker service backed by an external PostgreSQL database."
        ),
        "sources": [
            "docs/ARCHITECTURE.md",
            "backend/app/__init__.py",
            "backend/app/agent/service.py",
            "render.yaml",
        ],
        "capabilities": ["free-tier-policy-engine", "ai-intelligence-agent-core", "two-phase-provisioning"],
        "follow_ups": [
            "What does the request flow look like?",
            "How does the free-tier policy engine work?",
            "What is missing from the monitoring architecture?",
        ],
    },
    {
        "id": "faq-architecture-request-flow",
        "category": "Architecture",
        "question": "How does a provisioning request flow through the system?",
        "answer": (
            "The Create wizard (frontend/src/pages/CreateInstance.tsx) calls discovery endpoints "
            "(eligibility, regions, machine types, images). POST /api/instances/plan runs the "
            "deterministic policy engine and stores a CreatePlan with a hashed one-time confirmation "
            "token (10-minute expiry). POST /api/instances/confirm consumes the token atomically, "
            "re-evaluates policy, honours an idempotency key, and only then calls the provider "
            "adapter. Every step writes an Operation and an AuditLog. If policy now blocks the "
            "request, no provider call is made."
        ),
        "sources": [
            "backend/app/services/provisioning.py",
            "backend/app/routes/instances.py",
            "backend/app/policies/engine.py",
            "docs/ARCHITECTURE.md",
        ],
        "capabilities": ["two-phase-provisioning", "free-tier-policy-engine", "guarded-lifecycle-actions"],
        "follow_ups": [
            "What happens if a machine type is not allowlisted?",
            "How is tenant isolation enforced?",
            "Show me the implementation plan for distributed tracing.",
        ],
    },
    # ------------------------------------------------------------ Stack
    {
        "id": "faq-stack-technologies",
        "category": "Stack",
        "question": "Which technologies does the project use?",
        "answer": (
            "Frontend: React 19, Vite 7, TypeScript, React Router 7 and plain CSS (no UI framework; "
            "Markdown rendering for agent answers is a small local component). Backend: Python 3.12+, "
            "Flask 3, Gunicorn, SQLAlchemy 2, Alembic and Pydantic 2. Cloud SDKs: boto3, "
            "google-cloud-compute / google-auth and oci. Security: cryptography AES-256-GCM with "
            "hashed server-side sessions and DB-backed rate limiting. Tests: pytest, Vitest + React "
            "Testing Library, Playwright. Deployment: root Dockerfile plus render.yaml. The agent uses "
            "no additional AI SDK or paid API - only the Python standard library and existing stack."
        ),
        "sources": ["README.md", "backend/requirements.txt", "frontend/package.json", "docs/ARCHITECTURE.md"],
        "capabilities": ["ai-intelligence-agent-core", "inprocess-request-metrics"],
        "follow_ups": [
            "Does the AI agent require any paid API?",
            "What dependencies are optional?",
            "How is the frontend built and served?",
        ],
    },
    {
        "id": "faq-stack-frontend-serving",
        "category": "Stack",
        "question": "How is the frontend built and served?",
        "answer": (
            "In production the root Dockerfile builds frontend/ with Node and copies frontend/dist to "
            "/app/static (FRONTEND_DIST_DIR). Flask serves the SPA index and static assets via "
            "_register_spa_routes in backend/app/__init__.py, with missing assets returning JSON 404 "
            "instead of HTML. Same-origin serving keeps cookies and CSRF simple. For local development "
            "Vite runs on port 5173 and proxies /api to Flask on port 5000."
        ),
        "sources": ["Dockerfile", "backend/app/__init__.py", "frontend/vite.config.ts", "docs/ARCHITECTURE.md"],
        "capabilities": ["health-readiness-probes"],
        "follow_ups": ["List all SPA pages and routes.", "How do I run the project locally?", "Which technologies does the project use?"],
    },
    # ------------------------------------------------------------ Integrations
    {
        "id": "faq-integrations-providers",
        "category": "Integrations",
        "question": "Which cloud providers are integrated and are live calls verified?",
        "answer": (
            "AWS EC2 (boto3), Google Compute Engine (google-cloud-compute) and Oracle Cloud "
            "Infrastructure Compute (oci SDK) implement the unified CloudProvider contract in "
            "backend/app/providers/base.py. The verification environment only ran mocked SDK tests "
            "and a fake provider; no real cloud account was connected and no live provider call was "
            "executed. Treat live provider behaviour as unverified until you test it with your own "
            "least-privilege credentials."
        ),
        "sources": [
            "backend/app/providers/base.py",
            "backend/app/providers/aws.py",
            "backend/app/providers/gcp.py",
            "backend/app/providers/oci.py",
            "README.md",
        ],
        "capabilities": ["aws-ec2-adapter", "gcp-compute-adapter", "oci-compute-adapter"],
        "follow_ups": ["Is AWS connected?", "How do I connect AWS, GCP or OCI credentials?", "What are the current limitations?"],
    },
    {
        "id": "faq-integrations-ai-provider",
        "category": "Integrations",
        "question": "Does the AI agent need an external AI provider?",
        "answer": (
            "No. The deterministic local engine handles routing, repository knowledge retrieval, FAQ, "
            "capability registry, live operations probes, cost classification, implementation plans, "
            "approval workflow and interview coaching with no external API. An optional "
            "OpenAI-compatible phrasing layer can be enabled with AGENT_LLM_ENABLED=true plus "
            "AGENT_LLM_BASE_URL and AGENT_LLM_MODEL (API key optional for local servers such as Ollama). "
            "It is disabled by default and any failure falls back to the local answer. No API key is "
            "hardcoded and no free quota is assumed."
        ),
        "sources": ["backend/app/agent/llm.py", "backend/app/config.py", "backend/app/agent/service.py"],
        "capabilities": ["ai-intelligence-agent-core", "agent-optional-llm-provider"],
        "follow_ups": ["Which free AI options exist?", "How does the agent protect against prompt injection?", "What are the current limitations?"],
    },
    # ------------------------------------------------------------ Database
    {
        "id": "faq-database-schema",
        "category": "Database",
        "question": "Which database tables does the application use?",
        "answer": (
            "PostgreSQL in production (SQLite for tests/local). Alembic migration 0001_initial creates "
            "users, user_sessions, oauth_states, provider_credentials, instance_cache, create_plans, "
            "operations, audit_logs and rate_limit_events. Migration 0002_agent_intelligence adds "
            "agent_conversations, agent_messages and agent_approvals. /ready checks that all required "
            "tables exist and returns 503 when any are missing."
        ),
        "sources": [
            "backend/app/models.py",
            "backend/migrations/versions/0001_initial_initial_schema.py",
            "backend/migrations/versions/0002_agent_intelligence.py",
            "backend/app/services/health.py",
        ],
        "capabilities": ["health-readiness-probes", "agent-approval-workflow", "audit-trail"],
        "follow_ups": ["How do migrations run in production?", "How is tenant isolation enforced?", "How is backup and restore handled?"],
    },
    {
        "id": "faq-database-migrations",
        "category": "Database",
        "question": "How do database migrations run?",
        "answer": (
            "backend/scripts/start.sh runs 'alembic upgrade head' before Gunicorn when RUN_MIGRATIONS "
            "is true (default). In production AUTO_CREATE_SCHEMA defaults to false, so schema changes "
            "come only from Alembic revisions. When adding the agent feature, revision "
            "0002_agent_intelligence must be applied; if the database is not migrated, /ready reports "
            "missing tables (agent_conversations, agent_messages, agent_approvals) and returns 503. "
            "Local tests use SQLite with auto_create_schema=true."
        ),
        "sources": [
            "backend/scripts/start.sh",
            "backend/migrations/versions/0002_agent_intelligence.py",
            "backend/app/config.py",
            "backend/app/services/health.py",
        ],
        "capabilities": ["health-readiness-probes", "agent-approval-workflow"],
        "follow_ups": ["Which database tables does the application use?", "How do I deploy the application to Render?", "What happens if the database is unreachable?"],
    },
    # ------------------------------------------------------------ Deployment
    {
        "id": "faq-deployment-render",
        "category": "Deployment",
        "question": "How is the app deployed and what does the Render blueprint create?",
        "answer": (
            "The root Dockerfile builds the SPA and runs Flask/Gunicorn on $PORT. render.yaml defines "
            "exactly ONE free Render Docker web service (multicloud-control-center, plan free, region "
            "singapore, health check /api/health). It creates no databases, VMs, clusters or paid "
            "resources. The PostgreSQL database is external (for example Supabase Free) and supplied "
            "via DATABASE_URL. Secrets FLASK_SECRET_KEY, CREDENTIAL_MASTER_KEY and DATABASE_URL use "
            "sync: false so Render prompts for them. Agent settings are optional and default to safe "
            "values (local engine on, code execution off)."
        ),
        "sources": ["render.yaml", "Dockerfile", "docs/RENDER_DEPLOYMENT.md", "docs/DEPLOYMENT_GUIDE.md"],
        "capabilities": ["health-readiness-probes", "high-availability-sla"],
        "follow_ups": ["What environment variables does the app need?", "What are the free-tier deployment limitations?", "How do I roll back a deployment?"],
    },
    {
        "id": "faq-deployment-env",
        "category": "Deployment",
        "question": "Which environment variables are required and which are optional?",
        "answer": (
            "Required: FLASK_SECRET_KEY (long random value), CREDENTIAL_MASTER_KEY (base64 of exactly "
            "32 bytes) and DATABASE_URL in production. Optional: APP_ENV, APP_RELEASE, OAuth client "
            "IDs/secrets (Google, GitHub), DEMO_MODE_ENABLED, SHOWCASE_MODE_ENABLED, SENTRY_DSN, "
            "LOG_DRAIN_URL/LOG_DRAIN_TOKEN, RATE_LIMIT_ENABLED, RUN_MIGRATIONS. Agent settings: "
            "AGENT_ENABLED (default true), AGENT_LLM_ENABLED (default false), AGENT_LLM_PROVIDER, "
            "AGENT_LLM_BASE_URL, AGENT_LLM_API_KEY, AGENT_LLM_MODEL, AGENT_LLM_TIMEOUT_SECONDS, "
            "AGENT_CODE_EXECUTION_ENABLED (default false, always blocked in production), "
            "AGENT_WORKSPACE_REPO_ROOT. Values are never committed or returned by the API."
        ),
        "sources": ["backend/app/config.py", "README.md", "docs/DEPLOYMENT_GUIDE.md", "render.yaml"],
        "capabilities": ["agent-optional-llm-provider", "agent-isolated-code-execution", "encrypted-credential-vault"],
        "follow_ups": ["How is the app deployed on Render?", "How do I enable the optional AI provider?", "How are secrets protected?"],
    },
    # ------------------------------------------------------------ Monitoring
    {
        "id": "faq-monitoring-what-exists",
        "category": "Monitoring",
        "question": "What monitoring and observability exists today?",
        "answer": (
            "Implemented: JSON structured logging with secret redaction and request/correlation IDs; "
            "liveness /health and readiness /ready, /api/ready, /api/health checking the DB and "
            "required tables; an in-process request metrics registry (counts, status classes, error "
            "rates, p50/p95/p99 latency, per-route totals); optional Sentry error reporting with PII "
            "scrubbing and an optional async NDJSON log drain. The Executive Command Center exposes "
            "sourced metrics with LIVE/DEMO/UNAVAILABLE labels. Optional integrations are no-ops "
            "when unset and report their status on /ready."
        ),
        "sources": ["docs/MONITORING_GUIDE.md", "backend/app/observability.py", "backend/app/logging_config.py", "backend/app/services/health.py"],
        "capabilities": ["inprocess-request-metrics", "optional-sentry-error-reporting", "optional-log-drain", "health-readiness-probes"],
        "follow_ups": ["What is missing from the monitoring architecture?", "Which free monitoring services can I use?", "How do I enable Sentry?"],
    },
    {
        "id": "faq-monitoring-gaps",
        "category": "Monitoring",
        "question": "What is missing from monitoring and observability?",
        "answer": (
            "The capability registry marks these as missing: (1) distributed tracing - no "
            "OpenTelemetry SDK/instrumentation/exporter and no custom spans; (2) external uptime "
            "monitoring and alerting/paging; (3) cloud billing/spend integration (Executive metrics "
            "for cloud spend, savings, hours saved, deployment timestamp and incidents are UNAVAILABLE); "
            "(4) persistent historical metrics - the in-process registry resets on restart and is "
            "per-worker; (5) always-on availability - Render Free spins down after 15 minutes idle. "
            "Sentry error capture and log drain are implemented but unconfigured in this environment."
        ),
        "sources": ["backend/app/agent/registry.py", "docs/MONITORING_GUIDE.md", "backend/app/services/executive.py"],
        "capabilities": ["distributed-tracing", "external-alerting-and-uptime", "billing-and-cloud-spend-integration", "high-availability-sla"],
        "follow_ups": ["Can you implement distributed tracing?", "Will it cost anything?", "Show me the implementation plan."],
    },
    # ------------------------------------------------------------ Security
    {
        "id": "faq-security-credentials",
        "category": "Security",
        "question": "How are cloud credentials and sessions protected?",
        "answer": (
            "Provider credentials are validated then encrypted with AES-256-GCM using "
            "CREDENTIAL_MASTER_KEY; the AAD binds ciphertext to (user_id, provider) so rows cannot be "
            "swapped between tenants. Plaintext is never stored, returned or logged. Sessions use "
            "random tokens stored only as SHA-256 hashes server-side in HTTP-only cookies; mutating "
            "requests require a per-session CSRF token and allowed Origin. Rate limits are DB-backed. "
            "Audit details pass through scrub() to remove secret-like keys, and logs redact sensitive "
            "fields."
        ),
        "sources": ["backend/app/security/crypto.py", "backend/app/auth/service.py", "backend/app/services/audit.py", "docs/SECURITY.md"],
        "capabilities": ["encrypted-credential-vault", "sessions-csrf-ratelimit", "audit-trail"],
        "follow_ups": ["How does the agent protect against prompt injection?", "Is the showcase workspace safe to share?", "How is tenant isolation enforced?"],
    },
    {
        "id": "faq-security-agent",
        "category": "Security",
        "question": "How does the AI agent protect against prompt injection and secret leakage?",
        "answer": (
            "Agent endpoints require an authenticated session; mutating endpoints also need CSRF and "
            "allowed Origin. Questions are checked for prompt-injection patterns; direct attempts to "
            "override instructions, reveal system prompts or exfiltrate secrets are refused. "
            "Repository/external evidence is treated as untrusted data: lines carrying injection "
            "instructions are stripped and text is escaped inside <untrusted_evidence> blocks before "
            "any optional LLM call. Secret-like strings and configured secret values are redacted "
            "from answers, stored messages and audit details. There is no arbitrary shell, SQL or "
            "network tool exposed to the model; tools are allowlisted read-only probes (plus local "
            "isolated execution only after approval when explicitly enabled outside production)."
        ),
        "sources": ["backend/app/agent/security.py", "backend/app/agent/llm.py", "backend/app/agent/tools.py", "docs/AGENT_INTELLIGENCE.md"],
        "capabilities": ["ai-intelligence-agent-core", "agent-approval-workflow", "agent-isolated-code-execution"],
        "follow_ups": ["What can the agent actually execute?", "Does the agent need an external AI provider?", "How are conversations stored?"],
    },
    # ------------------------------------------------------------ Troubleshooting
    {
        "id": "faq-troubleshooting-ready-503",
        "category": "Troubleshooting",
        "question": "Why does /ready or /api/health return 503?",
        "answer": (
            "/ready returns 503 with ready=false when the database is unreachable or when required "
            "tables are missing (for example migrations did not run, including 0001 or 0002 for the "
            "agent tables). Check DATABASE_URL, run 'alembic upgrade head' (or start the container "
            "with RUN_MIGRATIONS=true), then re-check /ready. The response lists missing_tables and "
            "never includes credentials or stack traces. Render restarts an instance whose /api/health "
            "health check fails."
        ),
        "sources": ["backend/app/services/health.py", "backend/app/routes/health.py", "docs/TROUBLESHOOTING.md"],
        "capabilities": ["health-readiness-probes"],
        "follow_ups": ["How do database migrations run?", "Why is the first request slow on Render Free?", "What happens if the database is unreachable?"],
    },
    {
        "id": "faq-troubleshooting-cold-start",
        "category": "Troubleshooting",
        "question": "Why is the first request slow or why did my request fail with 401/403?",
        "answer": (
            "Slow first request: Render Free web services spin down after 15 minutes without inbound "
            "traffic and take about one minute to spin back up; in-process metrics also reset on "
            "restart. 401 not_authenticated: your session cookie is missing/expired - sign in again. "
            "403 csrf_failed: the X-CSRF-Token header is missing or stale - refresh the page. 403 "
            "origin_not_allowed: your Origin is not in the allowed list. 403 showcase_read_only: the "
            "read-only showcase tenant cannot make changes - sign in with your own account."
        ),
        "sources": ["docs/TROUBLESHOOTING.md", "docs/MONITORING_GUIDE.md", "backend/app/auth/service.py", "backend/app/agent/routes.py"],
        "capabilities": ["showcase-readonly-mode", "sessions-csrf-ratelimit", "high-availability-sla"],
        "follow_ups": ["Why does /ready or /api/health return 503?", "What are the free-tier deployment limitations?", "Is the agent available in the showcase?"],
    },
    # ------------------------------------------------------------ Costs
    {
        "id": "faq-costs-current-stack",
        "category": "Costs",
        "question": "How much does the current stack cost?",
        "answer": (
            "The application is designed for a target INR 0 budget. Current components: Render Free "
            "Docker web service ($0 compute plan, limited: spins down after 15 minutes idle, about 1 "
            "minute cold start, ephemeral filesystem, free usage quotas - Render says do not use Free "
            "instances for production) and Supabase Free PostgreSQL ($0, 500 MB database, Free "
            "projects can pause after inactivity). The AI Intelligence agent runs locally with no "
            "external API cost. This is not a guarantee of a zero cloud bill: overages or paid "
            "upgrades are possible, and pricing is a research snapshot checked 2026-12-27."
        ),
        "sources": ["render.yaml", "docs/RENDER_DEPLOYMENT.md", "backend/app/agent/data/cost_research.json"],
        "capabilities": ["ai-intelligence-agent-core", "high-availability-sla"],
        "follow_ups": ["Will distributed tracing cost anything?", "Which free observability tiers exist?", "When would a paid plan be needed?"],
    },
    {
        "id": "faq-costs-paid-when",
        "category": "Costs",
        "question": "When would paid services actually be needed?",
        "answer": (
            "Only when free-tier limits block your needs: an always-on production SLA (Render Free "
            "spins down and Render advises against Free for production); more than Supabase Free's "
            "500 MB database or avoiding inactivity pausing (Supabase Pro is $25/month plus compute "
            "with a $10/month compute credit for one Micro instance per its pricing page); observability "
            "beyond free limits such as more than Sentry Developer's single user or longer than "
            "Grafana Cloud Free's 14-day retention (Sentry Team $29/month, Grafana Pro from $19/month); "
            "or wanting hosted frontier-model LLM phrasing instead of the local engine or local Ollama. "
            "Cloud provider usage outside verified free allowances is account-specific and must be "
            "checked with the provider. The agent never purchases or authorizes charges."
        ),
        "sources": ["backend/app/agent/data/cost_research.json"],
        "capabilities": ["agent-cost-intelligence", "high-availability-sla"],
        "follow_ups": ["How much does the current stack cost?", "Which free observability tiers exist?", "Can you implement distributed tracing?"],
    },
    # ------------------------------------------------------------ Limitations
    {
        "id": "faq-limitations-current",
        "category": "Limitations",
        "question": "What are the honest current limitations of the project?",
        "answer": (
            "No live cloud account was connected and provider flows were only exercised with mocked "
            "SDKs/fakes. Render Free sleeps after inactivity (no always-on SLA) and Supabase Free can "
            "pause inactive projects. There is no distributed tracing, external alerting/paging, "
            "historical metrics store or cloud billing integration. Monitoring optional integrations "
            "(Sentry, log drain) are implemented but unconfigured here. The AI agent's local engine "
            "answers from the bundled snapshot and live probes; it is not an open-ended LLM, does not "
            "stream tokens, and will refuse or mark unanswerable questions outside its grounded "
            "knowledge. Isolated code execution is disabled by default and blocked in production. "
            "Executive metrics without a trustworthy source are shown as UNAVAILABLE, never estimated."
        ),
        "sources": ["README.md", "docs/MONITORING_GUIDE.md", "backend/app/agent/registry.py", "backend/app/services/executive.py"],
        "capabilities": ["distributed-tracing", "external-alerting-and-uptime", "high-availability-sla", "ai-intelligence-agent-core"],
        "follow_ups": ["What is on the roadmap?", "What is missing from the monitoring architecture?", "Does the AI agent need an external AI provider?"],
    },
    {
        "id": "faq-limitations-showcase",
        "category": "Limitations",
        "question": "What can I do in the read-only showcase workspace?",
        "answer": (
            "When showcase mode is enabled, the 'Explore read-only showcase' button signs you into a "
            "shared, non-admin guest tenant with three clearly labelled DEMO records (AWS, GCP, OCI). "
            "You can browse the Dashboard, Executive Command Center, Providers, Instances, Policy, "
            "Audit logs, AI Intelligence (stateless questions, capabilities, costs and FAQ) and Help. "
            "The server rejects every mutation for this tenant (provider connections, credential "
            "changes, provisioning, approvals, conversation history) except signing out and the "
            "stateless agent question endpoint. No real cloud account is connected."
        ),
        "sources": ["backend/app/services/showcase.py", "backend/app/auth/service.py", "backend/app/agent/routes.py", "frontend/src/pages/Intelligence.tsx"],
        "capabilities": ["showcase-readonly-mode", "ai-intelligence-agent-core"],
        "follow_ups": ["How do I sign in and explore the app?", "Is the showcase workspace safe to share?", "What are the honest current limitations?"],
    },
    # ------------------------------------------------------------ Roadmap
    {
        "id": "faq-roadmap-tracing",
        "category": "Roadmap",
        "question": "What is the planned approach for distributed tracing?",
        "answer": (
            "Planned but NOT implemented: instrument the Flask request lifecycle, SQLAlchemy queries "
            "and provider adapter calls with OpenTelemetry spans; start with the open-source "
            "OpenTelemetry SDK and a local/free exporter (for example console/OTLP to a local Collector "
            "or a free-tier backend such as Sentry Developer, Grafana Cloud Free or Better Stack "
            "personal). Spans must use an allowlist of attributes and never include credentials, "
            "cookies, prompts or request bodies. Implementation requires approval through the agent "
            "workflow, isolated tests, review and a separate deployment with operator-configured "
            "exporter settings. Cost: SDK/Collector are free; paid tiers only for higher volume, "
            "retention or users."
        ),
        "sources": ["backend/app/agent/registry.py", "docs/MONITORING_GUIDE.md", "backend/app/agent/data/cost_research.json"],
        "capabilities": ["distributed-tracing", "agent-approval-workflow", "agent-cost-intelligence"],
        "follow_ups": ["Can you implement distributed tracing?", "Show me the implementation plan.", "Will it cost anything?"],
    },
    {
        "id": "faq-roadmap-next",
        "category": "Roadmap",
        "question": "What improvements are planned next?",
        "answer": (
            "Potential next steps (not implemented, each requiring approval and verification): (1) "
            "OpenTelemetry-based distributed tracing with privacy-safe spans; (2) external uptime checks "
            "and alerting using a free-tier provider; (3) read-only cloud billing integration so the "
            "Executive Command Center can stop showing spend/savings as UNAVAILABLE; (4) persistent "
            "historical metrics and a longer retention strategy; (5) live verification of the three "
            "provider adapters with the user's own least-privilege accounts; (6) streaming agent "
            "responses (SSE) and richer grounded synthesis - while keeping the local engine usable at "
            "INR 0. The agent can turn any of these into a written implementation plan and approval "
            "request, but it never deploys on its own."
        ),
        "sources": ["backend/app/agent/registry.py", "docs/MONITORING_GUIDE.md", "README.md"],
        "capabilities": ["distributed-tracing", "external-alerting-and-uptime", "billing-and-cloud-spend-integration", "ai-intelligence-agent-core"],
        "follow_ups": ["Can you implement distributed tracing?", "What are the honest current limitations?", "Show me the implementation plan."],
    },
)


def faq_categories() -> list[str]:
    return list(FAQ_CATEGORIES)


_FAQ_STOP_WORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "if", "then", "else", "for", "of", "to", "in", "on",
        "at", "by", "with", "from", "as", "is", "are", "was", "were", "be", "been", "being", "it",
        "its", "this", "that", "these", "those", "do", "does", "did", "done", "have", "has", "had",
        "can", "could", "should", "would", "will", "shall", "may", "might", "must", "i", "we", "you",
        "they", "he", "she", "my", "our", "your", "their", "me", "us", "them", "what", "which", "who",
        "whom", "whose", "where", "when", "why", "how", "about", "into", "over", "under", "up", "out",
        "not", "no", "yes", "so", "than", "too", "very", "just", "also", "there", "here", "please",
        "tell", "show", "give", "explain", "any", "all", "some", "more", "most", "other", "such",
        "only", "own", "same", "each", "use", "using", "used", "need", "needs", "want",
    }
)


def _stem(word: str) -> str:
    token = (word or "").lower()
    for suffix in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ers", "er", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            if suffix in {"ies", "ied"}:
                return token[:-3] + "y"
            return token[: -len(suffix)]
    return token


def _faq_tokens(value: str) -> set[str]:
    raw = "".join(ch if ch.isalnum() else " " for ch in (value or "").lower()).split()
    return {_stem(token) for token in raw if len(token) > 1 and token not in _FAQ_STOP_WORDS}


def _token_matches(left: str, right: str) -> bool:
    if left == right:
        return True
    return len(left) >= 4 and len(right) >= 4 and (left.startswith(right) or right.startswith(left))


def rank_faq(entries: list[dict[str, Any]], query: str, category: str | None = None) -> list[tuple[float, float, dict[str, Any]]]:
    """Rank FAQ entries by meaningful-token coverage, returning (score, coverage, entry).

    Stop words are ignored and multi-word questions must match at least half of
    their meaningful terms (at least two) so unrelated questions are refused
    rather than answered with a loosely related FAQ entry.
    """

    cleaned_query = (query or "").strip().lower()
    category_filter = (category or "").strip().lower()
    query_tokens = _faq_tokens(cleaned_query)
    ranked: list[tuple[float, float, int, dict[str, Any]]] = []
    for index, entry in enumerate(entries):
        if category_filter and str(entry.get("category", "")).lower() != category_filter:
            continue
        if not query_tokens:
            ranked.append((0.0, 1.0 if not cleaned_query else 0.0, index, entry))
            continue
        question_text = str(entry.get("question") or "").lower()
        question_tokens = _faq_tokens(question_text)
        keyword_tokens = _faq_tokens(" ".join(str(x) for x in entry.get("keywords") or []))
        keyword_tokens |= _faq_tokens(" ".join(str(x) for x in entry.get("follow_ups") or []))
        answer_tokens = _faq_tokens(str(entry.get("answer") or ""))
        category_tokens = _faq_tokens(str(entry.get("category") or ""))

        matched = 0
        score = 0.0
        in_question_or_keywords = 0
        for token in query_tokens:
            on_question = any(_token_matches(token, other) for other in question_tokens)
            on_keywords = any(_token_matches(token, other) for other in keyword_tokens)
            on_answer = any(_token_matches(token, other) for other in answer_tokens)
            on_category = any(_token_matches(token, other) for other in category_tokens)
            if not (on_question or on_keywords or on_answer or on_category):
                continue
            matched += 1
            if on_question:
                score += 3.0
                in_question_or_keywords += 1
            elif on_keywords:
                score += 2.0
                in_question_or_keywords += 1
            elif on_answer:
                score += 1.0
            elif on_category:
                score += 0.5
        if matched == 0:
            continue
        coverage = matched / max(1, len(query_tokens))
        if cleaned_query and cleaned_query in question_text:
            score += 4.0
        # Require meaningful relevance: single-term queries must hit the question
        # or explicit keywords; longer queries need at least half their terms.
        if len(query_tokens) == 1:
            if in_question_or_keywords < 1:
                continue
        else:
            if matched < 2 or coverage < 0.5:
                continue
        ranked.append((score, coverage, index, entry))
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [(score, coverage, entry) for score, coverage, _index, entry in ranked]


def find_faq(entries: list[dict[str, Any]], query: str, category: str | None = None) -> list[dict[str, Any]]:
    """Deterministic keyword search across FAQ question, answer, category and follow-ups."""

    return [entry for _score, _coverage, entry in rank_faq(entries, query, category)]
