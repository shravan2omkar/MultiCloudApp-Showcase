# Demo Screenshot Provenance

All screenshots in this folder were captured with Playwright/Chromium from the **real application UI** built from the local repository (`frontend/dist` served by the actual Flask app via `backend/scripts/e2e_server.py --mode dev`, ephemeral SQLite, development sign-in, seeded demo records only).

- Capture date: 2026-12-28
- Live URL `https://multicloud-control-center.onrender.com` returned HTTP 502 for `/`, `/api/health` and `/api/auth/providers` at capture time, so live authenticated screens could not be captured.
- No authentication was bypassed: the local ephemeral server explicitly enables `DEV_AUTH_ENABLED=true` only outside production.
- No credentials, tokens, private cloud data or user records appear in the screenshots. Demo rows are labelled `DEMO DATA - not a real cloud resource`.
- No synthetic or AI-generated screenshots were used.

| File | Screen | Access |
| --- | --- | --- |
| `01-landing.png` | Public landing page `/` | Public |
| `02-login.png` | Sign-in screen `/login` (unconfigured OAuth buttons shown honestly) | Public |
| `03-dashboard.png` | Dashboard `/app` with 3 seeded demo records | Authenticated (local dev) |
| `04-executive.png` | Executive Command Center `/app/executive` | Authenticated (local dev) |
| `05-providers.png` | Providers `/app/providers` | Authenticated (local dev) |
| `06-instances.png` | Instances `/app/instances` | Authenticated (local dev) |
| `07-policy.png` | Free-tier policy `/app/policy` | Authenticated (local dev) |
| `08-audit.png` | Audit logs `/app/audit` | Authenticated (local dev) |
| `09-roadmap.png` | AI Intelligence Roadmap `/app/ai-roadmap` | Public |
| `10-demo.png` | Demo & Architecture `/app/demo` | Public |
| `11-demo-mobile.png` | Demo & Architecture at 390×844 | Public |
| `12-roadmap-mobile.png` | AI Intelligence Roadmap at 390×844 | Public |

The same files are mirrored under `frontend/public/demo-assets/` so the in-app guided demo can display them.
