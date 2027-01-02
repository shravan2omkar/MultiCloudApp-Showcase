# DEMO_SCRIPT.md — Presenter Narration & Speaking Notes

**Deck:** `EXECUTIVE_SHOWCASE.pptx` / `.pdf` (15 slides, current revision including password auth, monitoring and five-agent AI) is linked from the Demo page. The earlier `MultiCloud_Control_Center_Demo.pptx` / `.pdf` (20 slides) is preserved at the repo root and under `frontend/public/presentation/` for historical reference.
**Presenter:** Vanamala Shravan Kumar
**Live application:** `https://multicloud-control-center.onrender.com/app`
**GitHub:** `https://github.com/shravan2omkar/MultiCloudApp-Showcase`

> Honesty rule: live host returned HTTP 502 on 2026-12-28 and production OAuth was previously unconfigured. Use the locally verified screenshots in `docs/demo-assets/` as fallback and state their provenance. Never bypass authentication.

## Time allocation

| Part | Slides / screens | Minutes |
| --- | --- | --- |
| Introduction, problem, solution | 1–3 | 3 |
| Architecture, stack, request flow | 4–6 | 4 |
| Database, deployment, security | 7–9 | 4 |
| Application walkthrough + use cases | 10–13 + `/app/demo` guided demo | 4 |
| Engineering challenges, tech trade-offs | 14–15 | 2 |
| AI Intelligence roadmap | 16–19 + `/app/ai-roadmap` | 2–3 |
| Conclusion, Q&A | 20 | 1–2 |

## Guided narration (exact navigation)

1. **Slide 1 → `/` (Landing)** — "MultiCloud Control Center is a free-tier-first control plane for AWS EC2, GCP Compute Engine and OCI Compute. The objective is one governed interface instead of three consoles."
   *Expected screen:* hero, three provider cards, 4-step guardrail summary. *Talking point:* eligibility is a catalog match, not a zero-cost guarantee.
2. **Slide 2 → `/` problem framing** — Walk through the seven challenges: multi-cloud sprawl, fragmented visibility, operational complexity, security, cost, troubleshooting, lifecycle.
3. **Slide 3 → `/app/demo`** — Show the **LIVE / DEMO / PLANNED** legend. "Demo records are simulated locally and labelled; no real cloud provisioning is claimed."
4. **Slide 4 → `/app/demo` §3 Architecture** — Trace: Users → React SPA → Flask API → auth / business logic / policy engine / adapters → Supabase PostgreSQL + cloud APIs; observability and GitHub→Docker→Render alongside.
5. **Slide 5–6 → `/app/demo` §4 Technology decisions** — Explain React/TypeScript, Flask/Python SDKs, PostgreSQL/Supabase, Docker, Render, GitHub Actions and the 9-step request flow. Highlight policy check + explicit confirmation before step 8.
6. **Slide 7 → `/app/demo` §5 Database architecture** — Explain ephemeral Render disk vs persistent external Postgres; SQLAlchemy 2 + Alembic `0001_initial`; table groups; no credentials shown.
7. **Slide 8–9 → `/login`** — "Production is OAuth-only; development sign-in is disabled in production. Check `/api/auth/providers` before claiming sign-in works." Show disabled buttons honestly if unconfigured.
8. **Slide 10 → `/app/executive`** — Point to seven sections and `LIVE / DEMO / UNAVAILABLE` badges; external metrics appear as `—`.
9. **Slide 11 → `/app/providers` then `/app/instances`** — Provider contract, credential vault, unified inventory and `DEMO DATA` rows. No live cloud call during the demo.
10. **Slide 12 → `/app/policy` and `/app/audit`** — Catalog `2026-12-26.1`, public IP blocking, two-phase plan/confirm, scrubbed audit trail.
11. **Slide 13 → `/app/demo` → Start Guided Demo** — Use Previous/Next/Restart/Exit through all 9 steps; each step shows a real screenshot and links to the actual route without triggering provisioning.
12. **Slide 14–15 → `/app/demo` §§3–4** — Discuss documented challenges and trade-offs from `DECISIONS.md` and `PROJECT_STATE.md`.
13. **Slide 16–19 → `/app/ai-roadmap`** — Show **CONCEPT PREVIEW — NOT AN ACTIVE AI CHATBOT**, five agent cards, proposed architecture, model hosting constraints, all phases `PLANNED`.
14. **Slide 20 → conclusion** — Summarise built / deployed / verified / learned / next; invite feedback in GitHub Discussions.

## Demo fallback

If the live host is down or sign-in is unconfigured:
- Open `/app/demo` on a locally built single-origin server (`backend/scripts/e2e_server.py --mode dev --port 5057`, ephemeral SQLite, seeded demo records).
- Present the captured screenshots in `docs/demo-assets/` and explain they are from a local build of the real application, not synthetic images.
- Do not log in with shared credentials, bypass auth, or claim live cloud provisioning.

## Technical Q&A (concise)

- **Why Render?** One free Docker web service, HTTPS, readiness health check `/api/health`, env-driven secrets; minimal free-tier footprint. Limitation: sleeps when idle, 512 MB RAM, ephemeral disk.
- **Why Supabase?** Managed PostgreSQL free project with TLS session pooler; solves Render's ephemeral disk. Supabase Auth is not used.
- **Why PostgreSQL?** ACID transactions for two-phase plans, confirmation tokens, idempotency and audit records; SQLAlchemy 2 + Alembic migrations.
- **Why Docker?** Repeatable Node-build + Python-runtime single-origin image serving SPA and `/api/*`; avoids cross-site cookie/CORS complexity. Local Docker CLI unavailable; CI builds the image.
- **Why Flask?** Python native SDK ecosystem (boto3, google-cloud-compute, oci), explicit routing and middleware.
- **Why React?** Component-based typed UI, plain CSS design system, Vitest/RTL coverage, small bundle.
- **Why GitHub Actions?** Automated pytest, ruff, typecheck, Vitest, build, Playwright E2E, Docker build, pip-audit, npm audit, gitleaks. CI verification is separate from Render auto-deploy.
- **Why AWS, GCP and OCI?** Three widely used clouds with distinct free-tier rules; unified adapter contract plus one fail-closed policy engine demonstrates provider-independent governance.
- **How is authentication handled?** Google OAuth (PKCE + state + verified email), GitHub OAuth (state + verified email), dev login only outside production; random 256-bit session token in HTTP-only cookie with only SHA-256 hash stored in DB; per-session CSRF and Origin checks; DB-backed rate limiting. Current live availability depends on Render OAuth env configuration.
- **How are secrets protected?** AES-256-GCM credential vault with AAD bound to `(user_id, provider)`, 32-byte env-only master key, live provider validation, no plaintext returned or logged, secret-scrubbed audit details, `sync: false` in `render.yaml`, gitleaks in CI.
- **How does the app avoid paid provisioning?** Versioned exact allowlists (catalog `2026-12-26.1`), eligibility verification, public IP blocking, unknown-config fail-closed, two-phase plan/confirm with re-evaluation and one-time token, adapter-level `ensure_allowed` re-check, no auto-upgrades or paid fallbacks. Eligibility is not a zero-cost guarantee.
- **What is real versus simulated?** Real: auth, encryption, policy decisions, audit, health checks, mocked adapter contract. Simulated: `DEMO DATA` inventory records created only by explicit user action, never sent to providers. Unverified: live AWS/GCP/OCI provisioning against real accounts.
- **What are the deployment limitations?** One free Render service (512 MB, cold starts, ephemeral filesystem), external Postgres required, OAuth configuration required for production login, Docker build verified in CI (not locally), load testing not yet performed.
- **How will AI agents be integrated?** Proposed separate backend orchestration + agent router + read-only authorized tools + knowledge retrieval + audited responses, with tenant scope and redaction. No AI code exists yet.
- **Where will the AI model be hosted?** Separate opt-in inference layer recommended; Render free tier cannot host a practical LLM. Local dev prototyping, separate hosting or external API remain options; nothing deployed or purchased.
- **What happens when the AI provider is unavailable?** Planned graceful degradation: core application continues normally, chatbot returns an explicit unavailable message with no blocking of cloud operations. (Design intent, not yet implemented.)
