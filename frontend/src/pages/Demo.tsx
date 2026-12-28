import { useState } from "react";
import { Link } from "react-router-dom";

import { Alert, Badge, Card, PageHeader } from "../components/ui";

const LIVE_URL = "https://multicloud-control-center.onrender.com/app";
const GITHUB_URL = "https://github.com/shravan2omkar/MultiCloudApp-Showcase";
const PPTX_URL = "/presentation/MultiCloud_Control_Center_Demo.pptx";
const PDF_URL = "/presentation/MultiCloud_Control_Center_Demo.pdf";

const TECH_DECISIONS = [
  {
    name: "React 19 + TypeScript + Vite 7",
    role: "Component-based single-page UI, typed API client and fast production bundling.",
    reason: "Responsive, accessible interface with no heavyweight UI framework dependency.",
    advantages: "Type safety, small bundle, plain CSS design system, Vitest + Testing Library coverage.",
    limitations: "Client-side routing requires SPA fallback; no server-side rendering.",
    cost: "Frontend is built into the container image; no separate hosting cost.",
  },
  {
    name: "Python 3.12 + Flask 3 + Gunicorn",
    role: "REST API, authentication, policy engine, provider adapters and SPA static serving.",
    reason: "Python is the native ecosystem for boto3, google-cloud-compute and the OCI SDK.",
    advantages: "Compact, explicit request handling; Pydantic validation; SQLAlchemy 2 ORM.",
    limitations: "Render free plan runs one worker with threads; cold starts after idle.",
    cost: "Fits inside the single free Render web service.",
  },
  {
    name: "PostgreSQL (Supabase host)",
    role: "Persistent relational store for users, sessions, credentials metadata, inventory, plans, operations and audit logs.",
    reason: "Render free service has ephemeral disk; persistent external Postgres avoids data loss on redeploy.",
    advantages: "ACID transactions, relational constraints, SQLAlchemy + Alembic migrations, session pooler TLS.",
    limitations: "Requires an external database and secure DATABASE_URL management; free-tier quotas apply.",
    cost: "Supabase free project; no Render paid database add-on.",
  },
  {
    name: "Docker (root multi-stage image)",
    role: "Builds the Vite SPA with Node 24 and packages it with the Python 3.12 runtime as one single-origin image.",
    reason: "One container serves both the SPA and /api/*, avoiding cross-site cookie and CORS complexity.",
    advantages: "Repeatable build, non-root runtime, built-in /api/health healthcheck.",
    limitations: "Local Docker build cannot be verified on workstations without Docker CLI; CI performs the build.",
    cost: "No additional container orchestration or paid resources.",
  },
  {
    name: "Render free web service",
    role: "Hosts the Docker image at https://multicloud-control-center.onrender.com with health checks.",
    reason: "Blueprint-driven single-service deployment with HTTPS and automatic deploy from the release branch.",
    advantages: "Simple free-tier hosting, /api/health readiness probe, env-driven secrets.",
    limitations: "Sleeps when idle, limited CPU/memory, ephemeral filesystem; no background LLM hosting.",
    cost: "One free web service only; no VM, cluster or paid worker.",
  },
  {
    name: "GitHub + GitHub Actions",
    role: "Source control, public showcase repository and CI verification (pytest, ruff, Vitest, typecheck, build, E2E, Docker build, audits).",
    reason: "Automated checks on every push before a deployment is triggered.",
    advantages: "Repeatable verification, dependency and secret scanning, transparent public engineering history.",
    limitations: "CI passing does not itself deploy; Render auto-deploy is configured separately from its branch.",
    cost: "Public repository and standard GitHub Actions minutes.",
  },
];

const USE_CASES = [
  {
    title: "Multi-cloud visibility",
    problem: "Instances spread across AWS, GCP and OCI require separate consoles and mental models.",
    workflow: "Connect least-privilege credentials → sync inventory → view unified cards in Dashboard and Instances.",
    outcome: "One tenant-scoped inventory with provider, region, state and machine-type context.",
    status: "IMPLEMENTED (mock-tested; live provider calls unverified)",
    value: "Faster situational awareness without switching consoles.",
  },
  {
    title: "Cloud infrastructure inventory",
    problem: "Stale spreadsheets and undocumented resources hide configuration drift.",
    workflow: "Provider adapters normalise instance metadata into InstanceCache, surfaced in Instances and Instance detail.",
    outcome: "Consistent schema per instance with sync timestamps and DEMO DATA labels for simulated rows.",
    status: "IMPLEMENTED (adapter tests with mocked SDKs)",
    value: "Auditable inventory with a single consistent data model.",
  },
  {
    title: "Policy-controlled provisioning",
    problem: "Free-tier exploration can accidentally create billable resources.",
    workflow: "10-step wizard → server-side plan evaluation → one-time confirmation token → policy re-check → provider call.",
    outcome: "Only catalog-allowlisted configurations proceed; public IPs, unknown shapes and paid fallbacks are blocked.",
    status: "IMPLEMENTED (policy catalog 2026-12-26.1; live cloud provisioning unverified)",
    value: "Fail-closed guardrails with explicit human confirmation before any provider write.",
  },
  {
    title: "Security governance",
    problem: "Cloud keys copied into laptops or scripts are difficult to rotate and audit.",
    workflow: "Validate credential with provider → encrypt with AES-256-GCM bound to user+provider → never return plaintext.",
    outcome: "Encrypted vault plus sanitized metadata and secret-scrubbed audit trail.",
    status: "IMPLEMENTED (crypto, isolation and credential tests pass)",
    value: "Least-privilege credential handling with tenant isolation.",
  },
  {
    title: "Cost governance",
    problem: "Free-tier eligibility is often mistaken for a zero-cost guarantee.",
    workflow: "Versioned allowlists, eligibility checks, disk/count limits, public-IP blocking and explicit cost warnings.",
    outcome: "Eligible / requires verification / potentially chargeable / blocked decisions — never a '100% free' claim.",
    status: "IMPLEMENTED (48 policy tests pass)",
    value: "Prevents silent upgrades and documents residual provider billing risks.",
  },
  {
    title: "Monitoring and reliability",
    problem: "A failing deployment is hard to diagnose without probes and structured logs.",
    workflow: "Liveness /health, readiness /ready and /api/health; JSON logs with redaction; request IDs; optional Sentry/log drain.",
    outcome: "Health status derived from real database checks and in-process metrics; external metrics shown as UNAVAILABLE.",
    status: "IMPLEMENTED (optional Sentry/log drain disabled when unset)",
    value: "Honest operational visibility without fabricated metrics.",
  },
  {
    title: "Audit evidence",
    problem: "Provisioning decisions and credential changes need a traceable record.",
    workflow: "AuditLogger records plans, confirmations, blocked requests, lifecycle actions and credential events.",
    outcome: "Tenant-scoped audit log view with scrubbed details and request context.",
    status: "IMPLEMENTED (audit tests pass)",
    value: "Reviewable evidence for engineering and security reviews.",
  },
];

type DemoStep = {
  title: string;
  route: string;
  routeLabel: string;
  status: "LIVE" | "DEMO" | "PLANNED";
  screenshot: string;
  explains: string;
  expected: string;
};

const DEMO_STEPS: DemoStep[] = [
  {
    title: "1. Landing page and project framing",
    route: "/",
    routeLabel: "Open landing page",
    status: "LIVE",
    screenshot: "/demo-assets/01-landing.png",
    explains: "Public overview: objective, three cloud providers, how the fail-closed guardrails work, and links to this self-service demo.",
    expected: "Hero, provider cards and 4-step guardrail summary load without authentication.",
  },
  {
    title: "2. Authentication boundary",
    route: "/login",
    routeLabel: "Open sign-in screen",
    status: "LIVE",
    screenshot: "/demo-assets/02-login.png",
    explains: "Production accepts only configured OAuth providers (Google / GitHub) with hashed server-side sessions, HTTP-only cookies and CSRF tokens. Development sign-in is blocked in production.",
    expected: "Enabled providers depend on server configuration; disabled buttons are shown honestly when unconfigured. Public demo pages remain reachable without signing in.",
  },
  {
    title: "3. Dashboard and demo data",
    route: "/app",
    routeLabel: "Open Dashboard (requires sign-in)",
    status: "DEMO",
    screenshot: "/demo-assets/03-dashboard.png",
    explains: "Dashboard summarises connected providers, cached real instances, running/stopped counts and seeded demo inventory. Demo rows are explicitly marked 'DEMO DATA - not a real cloud resource' and never call provider APIs.",
    expected: "Seed/clear demo controls affect only the signed-in user's tenant.",
  },
  {
    title: "4. Executive Command Center",
    route: "/app/executive",
    routeLabel: "Open Executive Command Center",
    status: "LIVE",
    screenshot: "/demo-assets/04-executive.png",
    explains: "Seven sections (business overview, reliability, multi-cloud operations, security/governance, cost, automation, deployment/incidents) with metric definitions, sources and LIVE / DEMO / UNAVAILABLE labels.",
    expected: "Metrics without a trustworthy source appear as '—' rather than estimates.",
  },
  {
    title: "5. Cloud provider connections",
    route: "/app/providers",
    routeLabel: "Open Providers",
    status: "LIVE",
    screenshot: "/demo-assets/05-providers.png",
    explains: "AWS EC2, Google Compute Engine and OCI Compute adapters share one contract. Credentials are validated with the provider before AES-256-GCM encryption.",
    expected: "Connection metadata and eligibility status; no plaintext credentials are ever displayed.",
  },
  {
    title: "6. Infrastructure inventory and lifecycle",
    route: "/app/instances",
    routeLabel: "Open Instances",
    status: "DEMO",
    screenshot: "/demo-assets/06-instances.png",
    explains: "Unified inventory with state, region, machine type and demo badges. Start/reboot are gated by the verified catalog; stop/terminate require explicit confirmation.",
    expected: "Demo lifecycle actions stay local; real actions require a validated credential and server-side policy check.",
  },
  {
    title: "7. Free-tier policy enforcement",
    route: "/app/policy",
    routeLabel: "Open Free-tier policy",
    status: "LIVE",
    screenshot: "/demo-assets/07-policy.png",
    explains: "Versioned catalog 2026-12-26.1 with exact region, machine-type, image, disk and quota allowlists. Public IP requests and unknown configurations fail closed.",
    expected: "Eligibility is a catalog match, not a zero-cost guarantee.",
  },
  {
    title: "8. Security, audit and monitoring",
    route: "/app/audit",
    routeLabel: "Open Audit logs",
    status: "LIVE",
    screenshot: "/demo-assets/08-audit.png",
    explains: "Audit trail covers plans, confirmations, blocked requests, credential events and provider operations with secret scrubbing. Health and structured JSON logs support operational checks.",
    expected: "Tenant-scoped records only; no secrets or tokens in details.",
  },
  {
    title: "9. Guided demo and AI roadmap",
    route: "/app/demo",
    routeLabel: "Stay on Demo & Architecture",
    status: "PLANNED",
    screenshot: "/demo-assets/09-roadmap.png",
    explains: "This self-service walkthrough and the adjacent AI Intelligence Roadmap explain the architecture and the five planned agents. The AI assistant is a concept preview, not an active LLM service.",
    expected: "No AI inference, provisioning or destructive action is triggered while browsing.",
  },
];

export default function DemoPage() {
  const [stepIndex, setStepIndex] = useState<number | null>(null);
  const [showArchitecture, setShowArchitecture] = useState(true);
  const step = stepIndex === null ? null : DEMO_STEPS[stepIndex];

  return (
    <div className="page demo-page">
      <PageHeader
        eyebrow="Self-service presentation · 15–20 minutes"
        title="Demo & Architecture"
        description="A guided, public walkthrough of MultiCloud Control Center — what is implemented, how it is built and hosted, and what is planned next. No cloud credentials are required to read this page."
        actions={
          <div className="inline-actions wrap">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setStepIndex(0)}
              data-testid="start-guided-demo"
            >
              Start Guided Demo
            </button>
            <Link to="/app/ai-roadmap" className="btn btn-secondary">
              View AI Roadmap
            </Link>
          </div>
        }
      />

      <Alert tone="info" title="Honest status labels">
        <span className="status-legend">
          <Badge tone="ok">LIVE</Badge> implemented in the application ·{" "}
          <Badge tone="warn">DEMO</Badge> clearly labelled simulated records, no provider calls ·{" "}
          <Badge tone="neutral">PLANNED</Badge> proposed future work, not implemented.
        </span>
      </Alert>

      {step ? (
        <Card
          title={step.title}
          subtitle={`Step ${stepIndex! + 1} of ${DEMO_STEPS.length} · Guided demonstration`}
          actions={<Badge tone={step.status === "LIVE" ? "ok" : step.status === "DEMO" ? "warn" : "neutral"}>{step.status}</Badge>}
          className="guided-panel"
        >
          <div className="guided-grid">
            <div className="guided-copy">
              <p>{step.explains}</p>
              <p className="small muted">
                <strong>Expected screen:</strong> {step.expected}
              </p>
              <p className="small muted">
                <strong>Application route:</strong> <code>{step.route}</code>
              </p>
              <div className="inline-actions wrap">
                <Link to={step.route} className="btn btn-secondary btn-small">
                  {step.routeLabel}
                </Link>
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={() => setStepIndex((index) => Math.max(0, (index ?? 0) - 1))}
                  disabled={stepIndex === 0}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-small"
                  onClick={() =>
                    setStepIndex((index) =>
                      index === null || index >= DEMO_STEPS.length - 1 ? null : index + 1,
                    )
                  }
                >
                  {stepIndex === DEMO_STEPS.length - 1 ? "Finish Demo" : "Next"}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-small"
                  onClick={() => setStepIndex(0)}
                >
                  Restart Demo
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-small"
                  onClick={() => setStepIndex(null)}
                >
                  Exit Demo
                </button>
              </div>
            </div>
            <figure className="guided-figure">
              <img src={step.screenshot} alt={`${step.title} — application screenshot`} loading="lazy" />
              <figcaption className="small muted">
                Verified screenshot from the real application (local single-origin build; live host was unavailable at
                capture time). Provenance: docs/demo-assets/README.md.
              </figcaption>
            </figure>
          </div>
        </Card>
      ) : null}

      <Card title="1. Project overview" subtitle="Why MultiCloud Control Center exists">
        <p>
          MultiCloud Control Center is a free-tier-first control plane for <strong>AWS EC2</strong>,{" "}
          <strong>Google Compute Engine</strong> and <strong>Oracle Cloud Infrastructure Compute</strong>. A single
          server-side, fail-closed policy engine sits between the user and paid infrastructure: it uses exact versioned
          allowlists, blocks public IP requests and unknown configurations, never auto-upgrades or falls back to paid
          shapes, and requires explicit confirmation before provisioning.
        </p>
        <p className="small muted">
          An <em>eligible</em> policy result means the configuration matches the allowlist — not that a provider cannot
          bill for overages, egress or account terms. Presenter: Vanamala Shravan Kumar.
        </p>
        <div className="inline-actions wrap">
          <a href={LIVE_URL} className="btn btn-primary btn-small" target="_blank" rel="noreferrer">
            Open live application
          </a>
          <a href={GITHUB_URL} className="btn btn-secondary btn-small" target="_blank" rel="noreferrer">
            View source code on GitHub
          </a>
          <Badge tone="ok">IMPLEMENTED &amp; DEPLOYED</Badge>
        </div>
      </Card>

      <Card title="2. Problem statement" subtitle="Engineering problems addressed">
        <div className="grid grid-3">
          {[
            "Multiple cloud consoles and SDKs create fragmented infrastructure visibility.",
            "Operational complexity grows as regions, shapes and quotas diverge per provider.",
            "Free-tier experimentation can silently turn into billable resources.",
            "Credentials and secrets need encryption, rotation discipline and audit evidence.",
            "Troubleshooting requires reliable health probes and sourced operational metrics.",
            "Infrastructure lifecycle actions need guardrails and an explicit confirmation step.",
          ].map((item) => (
            <p key={item} className="feature-card">
              {item}
            </p>
          ))}
        </div>
      </Card>

      <Card
        title="3. High-level architecture"
        subtitle="Verified components and their relationships"
        actions={
          <button
            type="button"
            className="btn btn-ghost btn-small"
            onClick={() => setShowArchitecture((open) => !open)}
          >
            {showArchitecture ? "Hide Architecture" : "View Architecture"}
          </button>
        }
      >
        {showArchitecture ? (
          <div className="arch-diagram" role="img" aria-label="Architecture diagram: browser to React SPA to Flask API with auth, policy engine, provider adapters, PostgreSQL, observability and Render/Docker/GitHub Actions">
            <div className="arch-row">
              <div className="arch-node arch-node-accent">Users / Cloud Engineers</div>
              <div className="arch-arrow" aria-hidden="true">↓ HTTPS · same-origin cookies + CSRF</div>
              <div className="arch-node">React 19 + Vite + TypeScript SPA</div>
              <div className="arch-arrow" aria-hidden="true">↓ /api/* JSON</div>
              <div className="arch-node arch-node-accent">Flask 3 API (Gunicorn)</div>
            </div>
            <div className="arch-branch">
              <div className="arch-node">Auth: OAuth / hashed sessions / CSRF / rate limit</div>
              <div className="arch-node">Business logic: credentials, provisioning, audit</div>
              <div className="arch-node">Policy engine: catalog 2026-12-26.1 (fail-closed)</div>
              <div className="arch-node">Providers: boto3 (AWS) · GCP SDK · OCI SDK</div>
            </div>
            <div className="arch-row">
              <div className="arch-node">SQLAlchemy 2 + Alembic</div>
              <div className="arch-arrow" aria-hidden="true">↕ TLS</div>
              <div className="arch-node arch-node-accent">Supabase PostgreSQL</div>
              <div className="arch-arrow" aria-hidden="true">↔</div>
              <div className="arch-node">AWS / GCP / OCI APIs</div>
            </div>
            <div className="arch-branch">
              <div className="arch-node">Observability: JSON logs · /health, /api/health · optional Sentry / log drain</div>
              <div className="arch-node">Deployment: GitHub → GitHub Actions → Docker image → Render free web service</div>
            </div>
          </div>
        ) : null}
        <p className="small muted">
          One Docker image serves the SPA at <code>/</code> and the API at <code>/api/*</code>. Demo records stay in the
          user's tenant and never reach provider adapters. Optional Sentry and log drain integrations are no-ops when
          unset.
        </p>
      </Card>

      <Card title="4. Technology decisions" subtitle="Verified stack and documented trade-offs">
        <div className="grid grid-2">
          {TECH_DECISIONS.map((tech) => (
            <article key={tech.name} className="feature-card">
              <h3>{tech.name}</h3>
              <p><strong>Role:</strong> {tech.role}</p>
              <p><strong>Why selected:</strong> {tech.reason}</p>
              <p><strong>Advantages:</strong> {tech.advantages}</p>
              <p><strong>Limitations:</strong> {tech.limitations}</p>
              <p className="small muted"><strong>Cost:</strong> {tech.cost}</p>
            </article>
          ))}
        </div>
      </Card>

      <Card title="5. Database architecture" subtitle="Persistent PostgreSQL via Supabase (database host only)">
        <div className="grid grid-2">
          <div>
            <p>
              Production requires an external PostgreSQL <code>DATABASE_URL</code> (Supabase session pooler with TLS is
              recommended because Render free has an ephemeral filesystem). Supabase Auth is <strong>not</strong> used;
              application authentication is implemented in Flask.
            </p>
            <p>
              SQLAlchemy 2 manages connections with configurable pool size/overflow and <code>pool_pre_ping</code>;
              Alembic migration <code>0001_initial</code> runs at container startup via <code>backend/scripts/start.sh</code>.
              SQLite is used only for local development and tests.
            </p>
          </div>
          <div>
            <h3 className="small">Verified table groups (0001_initial)</h3>
            <ul className="list-tight">
              <li><code>users</code>, <code>user_sessions</code>, <code>oauth_states</code> — identity and hashed sessions</li>
              <li><code>provider_credentials</code> — AES-256-GCM ciphertext, nonce, sanitized metadata</li>
              <li><code>instance_cache</code> — inventory and labelled demo rows</li>
              <li><code>create_plans</code>, <code>operations</code> — two-phase provisioning and idempotency</li>
              <li><code>audit_logs</code>, <code>rate_limit_events</code> — scrubbed audit trail and rate limits</li>
            </ul>
            <p className="small muted">
              No credentials or connection strings are shown on this page. Backups and restore guidance live in{" "}
              <code>docs/BACKUP_RESTORE.md</code>.
            </p>
          </div>
        </div>
      </Card>

      <Card title="6. Deployment workflow" subtitle="CI verification and Render deployment are distinct steps">
        <div className="arch-diagram" role="img" aria-label="Deployment workflow: developer to GitHub to GitHub Actions checks to Docker image to Render web service to Supabase PostgreSQL">
          <div className="arch-row">
            <div className="arch-node">Developer</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">GitHub repository</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">GitHub Actions (CI checks)</div>
          </div>
          <div className="arch-row">
            <div className="arch-node">Root Dockerfile (Node build + Python runtime)</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node arch-node-accent">Render free web service</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">Supabase PostgreSQL</div>
          </div>
        </div>
        <p className="small muted">
          <code>render.yaml</code> defines one free Docker web service with <code>/api/health</code> readiness checks and
          all secrets <code>sync: false</code>. Startup runs Alembic migrations then Gunicorn on <code>$PORT</code>.
          GitHub Actions verifies code, tests, build, Docker image and dependency/secret scans; Render auto-deploy is
          configured separately from the release branch.
        </p>
      </Card>

      <Card title="7. Real-world use cases" subtitle="Problem → workflow → outcome → status">
        <div className="grid grid-2">
          {USE_CASES.map((item) => (
            <article key={item.title} className="feature-card">
              <h3>{item.title}</h3>
              <p><strong>Problem:</strong> {item.problem}</p>
              <p><strong>Workflow:</strong> {item.workflow}</p>
              <p><strong>Expected result:</strong> {item.outcome}</p>
              <p className="small"><strong>Engineering benefit:</strong> {item.value}</p>
              <Badge tone="ok">{item.status}</Badge>
            </article>
          ))}
        </div>
      </Card>

      <Card
        title="8. Guided demonstration"
        subtitle="Step-by-step walkthrough using existing routes — read-only, never provisions cloud resources"
        actions={<button type="button" className="btn btn-primary btn-small" onClick={() => setStepIndex(0)}>Start Guided Demo</button>}
      >
        <ol className="steps-list">
          {DEMO_STEPS.map((item, index) => (
            <li key={item.title}>
              <button type="button" className="link-button" onClick={() => setStepIndex(index)}>
                {item.title}
              </button>{" "}
              <Badge tone={item.status === "LIVE" ? "ok" : item.status === "DEMO" ? "warn" : "neutral"}>{item.status}</Badge>
            </li>
          ))}
        </ol>
        <p className="small muted">
          Screenshots are captured from the real application (live deployment where reachable, otherwise locally built
          and clearly labelled). The guided demo never calls <code>/api/instances/plan</code>,{" "}
          <code>/api/instances/confirm</code> or lifecycle actions.
        </p>
      </Card>

      <Card title="9. Presentation downloads & exploration" subtitle="15–20 minute presenter deck and public links">
        <div className="grid grid-3">
          <a href={PPTX_URL} download className="btn btn-primary btn-block">Download Presentation (PPTX)</a>
          <a href={PDF_URL} download className="btn btn-secondary btn-block">Download Presentation (PDF)</a>
          <a href={LIVE_URL} target="_blank" rel="noreferrer" className="btn btn-secondary btn-block">Open Live Application</a>
          <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="btn btn-secondary btn-block">View Source Code</a>
          <Link to="/app/ai-roadmap" className="btn btn-secondary btn-block">View AI Roadmap</Link>
          <a href={`${GITHUB_URL}/discussions`} target="_blank" rel="noreferrer" className="btn btn-ghost btn-block">
            Technical Feedback (GitHub Discussions)
          </a>
        </div>
      </Card>

      <Card title="10. Feedback" subtitle="Public destination — no visitor data stored by this application">
        <p>
          Questions, architecture reviews and demo feedback are welcome in the public{" "}
          <a href={`${GITHUB_URL}/discussions`} target="_blank" rel="noreferrer">GitHub Discussions</a> or{" "}
          <a href={`${GITHUB_URL}/issues`} target="_blank" rel="noreferrer">Issues</a> for the showcase repository.
          This page does not collect visitor information or write to the database.
        </p>
      </Card>
    </div>
  );
}
