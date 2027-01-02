"""Build EXECUTIVE_SHOWCASE.pptx and EXECUTIVE_SHOWCASE.pdf from local screenshots.

All screenshots were captured from the local verified revision on 2027-01-02.
The deck must keep deployment/verification boundaries explicit.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "docs" / "demo-assets" / "showcase-2027-01-02"
OUT_PPTX = ROOT / "EXECUTIVE_SHOWCASE.pptx"
OUT_PDF = ROOT / "EXECUTIVE_SHOWCASE.pdf"

NAVY = RGBColor(10, 20, 38)
SLATE = RGBColor(17, 32, 56)
WHITE = RGBColor(244, 247, 251)
MUTED = RGBColor(174, 190, 212)
TEAL = RGBColor(45, 212, 191)
GOLD = RGBColor(250, 204, 21)
RED = RGBColor(248, 113, 113)
PANEL = RGBColor(20, 38, 66)

SLIDES: list[dict] = [
    {
        "title": "MultiCloud Control Center",
        "subtitle": "Executive Showcase - free-tier-first multi-cloud governance, monitoring and governed AI assistance",
        "bullets": [
            "AWS EC2 | Google Compute Engine | Oracle Cloud Infrastructure Compute",
            "Zero-budget architecture: React 19 + Flask 3 + PostgreSQL + one free Render service",
            "Prepared 2027-01-02 from locally verified revision on feature/public-showcase",
            "Status: implemented and tested locally; uncommitted, unpushed and undeployed for this revision",
        ],
        "image": None,
    },
    {
        "title": "Executive summary",
        "subtitle": "What exists, what is verified, what is not",
        "bullets": [
            "Core control plane: credential vault, fail-closed policy engine, two-phase provisioning, lifecycle guards, audit trail",
            "Executive Command Center: every metric labelled LIVE / DEMO / UNAVAILABLE; no invented numbers",
            "New in this revision: email/password auth, read-only showcase, monitoring with incident detection, five-agent AI console",
            "Evidence-derived roadmap: 24 IMPLEMENTED AND VERIFIED, 5 IMPLEMENTED BUT UNVERIFIED, 3 PLANNED, 1 BLOCKED",
            "Local verification: 211 backend tests, 30 frontend tests, 6 Playwright E2E tests, ruff and typecheck/build pass",
            "Not verified: Render deployment of this revision, production PostgreSQL migrations 0002/0003, live cloud accounts",
        ],
        "image": "01-landing.png",
    },
    {
        "title": "Architecture",
        "subtitle": "Single-origin deployment with explicit trust boundaries",
        "bullets": [
            "React 19 / Vite 7 SPA -> Flask 3 API -> PostgreSQL (Supabase free tier in production)",
            "Provider adapters: boto3 (AWS), google-cloud-compute (GCP), oci (OCI); all mocked in tests",
            "AES-256-GCM credential vault bound to user + provider; secrets never returned or logged",
            "Hashed server-side sessions, HTTP-only cookies, CSRF tokens, origin checks, DB-backed rate limits",
            "Docker multi-stage build: node:24-alpine frontend -> python:3.12-slim runtime; copies backend/requirements.txt",
            "Optional services (Sentry, log drain, SMTP, LLM provider) degrade gracefully and report not configured",
        ],
        "image": None,
    },
    {
        "title": "Free-tier governance and safety",
        "subtitle": "Server-side guardrails, not UI-only warnings",
        "bullets": [
            "Central fail-closed policy engine: unknown configuration is blocked; auto-upgrade is always blocked",
            "Provisioning requires plan -> policy check -> explicit confirmation token -> provider action",
            "Lifecycle actions (start/reboot/stop/terminate) pass the same policy and confirmation checks",
            "Credential validation happens before encrypted storage; audit logs scrub secret-like fields",
            "Demo mode rows are explicitly flagged and labelled; they never impersonate real cloud resources",
            "No real cloud resources, paid plans, domains or trials are created by this repository",
        ],
        "image": "12-providers.png",
    },
    {
        "title": "Executive Command Center",
        "subtitle": "Sourced metrics with strict data-basis labels",
        "bullets": [
            "Seven sections: business, reliability, multi-cloud operations, security, cost, automation, deployment/incidents",
            "Every metric carries definition, source, timestamp and data_basis: live / demo / unavailable",
            "Metrics without a trustworthy source return value: null and display as unavailable",
            "No fabricated cloud spend, savings, effort saved, deployment timestamp or incident tracker",
            "Filters: window 24h / 7d / 30d / all and provider all / aws / gcp / oci",
        ],
        "image": "07-executive.png",
    },
    {
        "title": "Public showcase and demo experience",
        "subtitle": "Works unauthenticated; read-only workspace is enforced server-side",
        "bullets": [
            "Guided Demo & Architecture page with presentation downloads and step-by-step walkthrough",
            "Read-only showcase tenant (SHOWCASE_MODE_ENABLED): shared guest with three labelled demo VMs",
            "Server-side mutation allowlist: only logout and stateless /api/agent/ask are permitted for showcase",
            "Evidence-derived AI roadmap at /app/ai-roadmap fetches /api/roadmap instead of static claims",
            "Existing screenshots/presentation assets are preserved; new captures are in docs/demo-assets/showcase-2027-01-02",
        ],
        "image": "02-demo-architecture.png",
    },
    {
        "title": "Authentication and account security",
        "subtitle": "OAuth, password accounts and local development sign-in",
        "bullets": [
            "Email/password: scrypt hashing, single-use hashed verification/reset tokens, session revocation on reset",
            "Register, login, resend, forgot/reset endpoints are rate-limited and Origin-checked",
            "SMTP delivery is optional; if unconfigured, delivery status is reported honestly and never faked",
            "Google and GitHub OAuth with PKCE/one-time state; dev login refused in production by config validation",
            "Showcase account cannot use password login or password reset",
        ],
        "image": "04-login.png",
    },
    {
        "title": "Monitoring and incident detection",
        "subtitle": "Persisted aggregate telemetry plus current-process live metrics",
        "bullets": [
            "Middleware records per-route/per-minute status counts and latency histograms; no bodies, query strings or IPs",
            "Monitoring API: overview, history, incidents and coverage; authenticated and readable by showcase tenant",
            "Deterministic incident detection for 5xx spikes, latency regressions and unhandled exceptions",
            "Recovery is verified only after a clean window; incidents carry measured evidence, not AI hypotheses",
            "External uptime checks, paging/alert transport, tracing and Render API integration are NOT configured",
            "React /app/monitoring page calls the real API; no timeout-simulated metrics",
        ],
        "image": "11-monitoring.png",
    },
    {
        "title": "MultiCloudApp Intelligence",
        "subtitle": "Five agents, one deterministic engine, optional LLM phrasing only",
        "bullets": [
            "Without an LLM the UI explicitly states: Knowledge and rule-based assistance active. Generative AI provider not configured.",
            "Grounded answers cite repository snapshot files, live read-only probes or dated cost research",
            "Conversation management is tenant-scoped: list, read, Markdown export, delete; secrets redacted before storage",
            "Optional OpenAI-compatible provider only phrases eligible low-risk answers; failures fall back locally",
            "No paid AI API, no hosted model on Render, no Ollama requirement; deterministic search/FAQ/registry/costs work offline",
        ],
        "image": "09-agent-answer.png",
    },
    {
        "title": "Five specialized agents",
        "subtitle": "Shared routing, registry, tools, authorization, audit and error handling",
        "bullets": [
            "Knowledge Agent: architecture, docs, schema, routes, FAQ and capability explanations with citations",
            "Operations Agent: read-only readiness, metrics, tenant connection state and monitoring evidence",
            "Engineering Agent: gap analysis, implementation plans and approval proposals; never auto-deploys",
            "Cost Intelligence Agent: dated FREE / FREE-TIER-LIMITED / PAID classifications with INR estimates",
            "Interview Coach Agent: grounded pitches and Q&A for CTO, principal, director, SRE and architect audiences",
        ],
        "image": None,
    },
    {
        "title": "Capability registry and evidence-derived roadmap",
        "subtitle": "Statuses are computed from implementation files and test-snapshot evidence",
        "bullets": [
            "33 capabilities: 24 IMPLEMENTED AND VERIFIED, 5 IMPLEMENTED BUT UNVERIFIED, 3 PLANNED, 1 BLOCKED",
            "IMPLEMENTED BUT UNVERIFIED: AWS/GCP/OCI adapters (mocked tests only), isolated runner (disabled), optional LLM provider",
            "PLANNED: distributed tracing, external uptime alerting/paging, cloud billing integration",
            "BLOCKED: always-on multi-region SLA cannot be guaranteed on one free Render instance",
            "Runtime API: GET /api/roadmap (public, non-secret) and GET /api/agent/capabilities (authenticated)",
        ],
        "image": "03-ai-roadmap.png",
    },
    {
        "title": "Safety, approvals and audit",
        "subtitle": "Consequential operations require explicit human approval",
        "bullets": [
            "Approval is bound to exact capability, action/parameters, tenant and user; pending/rejected states cannot execute",
            "Execution requires separate confirm: true and an allowlisted isolated runner disabled by default and blocked in production",
            "Prompt-injection attempts are refused and surfaced as safety controls, not followed",
            "Secret redaction, tenant isolation and read-only tool policy are covered by automated tests",
            "Approval request, decision and execution attempts are written to the tenant-scoped audit log",
            "Nothing is pushed, merged, deployed or purchased automatically",
        ],
        "image": "10-agent-capabilities.png",
    },
    {
        "title": "Verification evidence (local)",
        "subtitle": "2027-01-02 on branch feature/public-showcase (uncommitted worktree)",
        "bullets": [
            "Backend: pytest 211 passed; ruff check app tests all checks passed",
            "Frontend: npm run typecheck passed; npm test 6 files / 30 tests passed; npm run build succeeded",
            "Playwright E2E: 6 passed on dev and production-configuration local servers",
            "Knowledge snapshot regenerated: 27 docs, 64 routes, 19 tables, 33 capabilities, 24 FAQ entries",
            "Not executed locally: Docker build (Docker unavailable), gitleaks (not installed), live production checks",
            "Earlier session verified /api/health on the older 1f47ac4 deployment; latest retry could not connect",
        ],
        "image": None,
    },
    {
        "title": "Deployment status and boundaries",
        "subtitle": "No deployment, push or publication was performed for this revision",
        "bullets": [
            "Approved repo: github.com/shravan2omkar/MultiCloudApp-Showcase; development branch feature/public-showcase",
            "Existing Render service and failed deployment dep-dcnri0mk1f9s739rcv3g not inspected: no Render credentials",
            "Failed log referenced root requirements.txt / python:3.9-slim, which do not exist on this branch; root cause unproven",
            "Next, after explicit authorization: commit/push feature/public-showcase, deploy, run migrations 0002/0003, verify live",
            "Then capture genuine production screenshots and finalize LinkedIn post; publishing is not approved",
            "Budget remains strictly zero: no paid infrastructure, AI APIs, database/hosting upgrades or monitoring",
        ],
        "image": "06-dashboard.png",
    },
    {
        "title": "Thank you",
        "subtitle": "MultiCloud Control Center - governed multi-cloud operations on a zero-cost foundation",
        "bullets": [
            "Repository: https://github.com/shravan2omkar/MultiCloudApp-Showcase",
            "Production host (existing older revision): https://multicloud-control-center.onrender.com",
            "Docs: docs/AI_ARCHITECTURE.md, docs/AI_AGENT_REGISTRY.md, docs/AI_ROADMAP.md, docs/CAPABILITY_REGISTRY.md",
            "Evidence: docs/TEST_RESULTS.md, docs/SECURITY_REVIEW.md, DEPLOYMENT_STATUS.md, FINAL_DELIVERY_REPORT.md",
            "All screenshots in this deck were captured from the local verified revision on 2027-01-02",
        ],
        "image": "13-ai-roadmap-mobile.png",
    },
]


def add_image_fit(slide, image_path: Path, left: float, top: float, max_w: float, max_h: float) -> None:
    if not image_path.exists():
        return
    with Image.open(image_path) as img:
        w, h = img.size
    ratio = w / h
    box_ratio = max_w / max_h
    if ratio >= box_ratio:
        width = max_w
        height = max_w / ratio
    else:
        height = max_h
        width = max_h * ratio
    x = left + (max_w - width) / 2
    y = top + (max_h - height) / 2
    slide.shapes.add_picture(str(image_path), Inches(x), Inches(y), width=Inches(width), height=Inches(height))


def build_pptx() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for index, spec in enumerate(SLIDES, start=1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        bg.fill.solid()
        bg.fill.fore_color.rgb = NAVY
        bg.line.fill.background()

        accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.12))
        accent.fill.solid()
        accent.fill.fore_color.rgb = TEAL
        accent.line.fill.background()

        title_box = slide.shapes.add_textbox(Inches(0.55), Inches(0.35), Inches(12.2), Inches(0.75))
        tf = title_box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = spec["title"]
        p.font.size = Pt(34 if index > 1 else 42)
        p.font.bold = True
        p.font.color.rgb = WHITE
        p.font.name = "Calibri"

        sub_box = slide.shapes.add_textbox(Inches(0.58), Inches(1.1), Inches(12.1), Inches(0.5))
        stf = sub_box.text_frame
        stf.word_wrap = True
        sp = stf.paragraphs[0]
        sp.text = spec["subtitle"]
        sp.font.size = Pt(17)
        sp.font.color.rgb = TEAL
        sp.font.name = "Calibri"

        has_image = bool(spec.get("image") and (SHOTS / str(spec["image"])).exists())
        text_width = 5.6 if has_image else 12.1
        panel = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(0.55),
            Inches(1.85),
            Inches(text_width),
            Inches(5.15),
        )
        panel.fill.solid()
        panel.fill.fore_color.rgb = PANEL
        panel.line.color.rgb = SLATE
        panel.adjustments[0] = 0.04

        body = slide.shapes.add_textbox(Inches(0.8), Inches(2.05), Inches(text_width - 0.5), Inches(4.75))
        btf = body.text_frame
        btf.word_wrap = True
        btf.vertical_anchor = MSO_ANCHOR.TOP
        for bi, bullet in enumerate(spec["bullets"]):
            para = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
            para.text = f"- {bullet}"
            para.font.size = Pt(15.5 if len(spec["bullets"]) <= 5 else 14)
            para.font.color.rgb = WHITE
            para.font.name = "Calibri"
            para.space_after = Pt(9)

        if has_image:
            add_image_fit(slide, SHOTS / str(spec["image"]), 6.35, 1.85, 6.4, 5.15)

        number_box = slide.shapes.add_textbox(Inches(12.3), Inches(7.05), Inches(0.9), Inches(0.3))
        np_ = number_box.text_frame.paragraphs[0]
        np_.text = f"{index}/{len(SLIDES)}"
        np_.font.size = Pt(10)
        np_.font.color.rgb = MUTED

    prs.save(str(OUT_PPTX))
    print(f"Wrote {OUT_PPTX.name} ({len(SLIDES)} slides)")


def _wrap(text: str, width: int = 62) -> list[str]:
    return textwrap.wrap(text, width=width) or [""]


def build_pdf() -> None:
    page_w, page_h = 13.333 * 72, 7.5 * 72
    c = canvas.Canvas(str(OUT_PDF), pagesize=(page_w, page_h))
    for index, spec in enumerate(SLIDES, start=1):
        c.setFillColorRGB(10 / 255, 20 / 255, 38 / 255)
        c.rect(0, 0, page_w, page_h, fill=1, stroke=0)
        c.setFillColorRGB(45 / 255, 212 / 255, 191 / 255)
        c.rect(0, page_h - 9, page_w, 9, fill=1, stroke=0)

        c.setFillColorRGB(244 / 255, 247 / 255, 251 / 255)
        c.setFont("Helvetica-Bold", 26 if index > 1 else 32)
        c.drawString(40, page_h - 52, spec["title"])
        c.setFillColorRGB(45 / 255, 212 / 255, 191 / 255)
        c.setFont("Helvetica", 13)
        c.drawString(42, page_h - 76, spec["subtitle"])

        image_name = spec.get("image")
        image_path = SHOTS / str(image_name) if image_name else None
        has_image = bool(image_path and image_path.exists())
        text_x = 42
        text_w = 390 if has_image else page_w - 84
        panel_top = page_h - 98
        panel_h = 440
        c.setFillColorRGB(20 / 255, 38 / 255, 66 / 255)
        c.roundRect(text_x - 8, panel_top - panel_h, text_w + 16, panel_h, 10, fill=1, stroke=0)

        y = panel_top - 24
        c.setFillColorRGB(244 / 255, 247 / 255, 251 / 255)
        c.setFont("Helvetica", 11)
        for bullet in spec["bullets"]:
            lines = _wrap(bullet, 64 if has_image else 122)
            for li, line in enumerate(lines):
                prefix = "- " if li == 0 else "  "
                c.drawString(text_x + 6, y, prefix + line)
                y -= 15
            y -= 7

        if has_image and image_path:
            img = ImageReader(str(image_path))
            iw, ih = img.getSize()
            box_x, box_y, box_w, box_h = 458, panel_top - panel_h, 480, panel_h
            ratio = iw / ih
            if ratio >= box_w / box_h:
                w = box_w
                h = box_w / ratio
            else:
                h = box_h
                w = box_h * ratio
            c.drawImage(img, box_x + (box_w - w) / 2, box_y + (box_h - h) / 2, width=w, height=h)

        c.setFillColorRGB(174 / 255, 190 / 255, 212 / 255)
        c.setFont("Helvetica", 8)
        c.drawRightString(page_w - 30, 18, f"{index}/{len(SLIDES)}")
        c.showPage()
    c.save()
    print(f"Wrote {OUT_PDF.name} ({len(SLIDES)} pages)")


if __name__ == "__main__":
    build_pptx()
    build_pdf()
