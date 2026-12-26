# Publication Manifest

**Prepared:** 2026-12-26
**Clean branches:** `main` and `feature/public-showcase` (independent orphan commit; identical application tree)
**Commit:** HEAD of both clean branches (SHA reported in the final delivery report)
**Status:** Prepared for review. **Not pushed, not deployed.** Push requires explicit user approval.

## 1. Release contents

The clean release tree contains **129 files**. `main` and `feature/public-showcase`
point at the same orphan commit, so their application code is identical.

| Area | Files | Notes |
| --- | --- | --- |
| Backend application (`backend/app/`) | 38 | Flask app, auth, policy engine, providers, routes, services, observability, logging |
| Backend migrations/config/scripts | 10 | Alembic config + `0001_initial`, `start.sh`, `e2e_server.py`, requirements, `pyproject.toml`, `.dockerignore` |
| Backend tests | 15 | Network-free pytest suite with mocked SDKs/fakes |
| Frontend source (`frontend/src/`) | 24 | Pages (incl. Executive), components, API/auth, styles, types |
| Frontend tests | 5 | Vitest + React Testing Library |
| Frontend E2E | 5 | Playwright config, specs, helpers, server wrapper |
| Frontend config/assets | 8 | `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `favicon.svg`, `.env.example`, `.gitignore` |
| Docs (`docs/`) | 13 | Architecture, security, policy, provider setup, deployment, monitoring, backup/restore, release notes, guides |
| CI / deployment | 5 | `.github/workflows/ci.yml`, root `Dockerfile`, `backend/Dockerfile`, `render.yaml`, `docker-compose.yml` |
| Repository hygiene | 6 | `.gitattributes`, `.gitignore`, `.dockerignore`, `.gitleaks.toml`, `PUBLICATION_MANIFEST.md`, `README.md` |
| **Total** | **129** | |

## 2. Explicitly excluded from the release

The clean branches do not contain, and their history does not reach, any of the
following:

- Terraform state and backups (`*.tfstate`, `*.tfstate.*`), `.terraform/` vendor/cache directories, Terraform provider files and lock files.
- Legacy deployment logs, configuration dumps and reports (`deployment_log*.txt`, `all-configs.*`, `full_details.*`, `ALL_DOCS*`, `Full_Project.*`, `ProjectStructure.txt`, PDFs, `backend.zip`).
- Old AWS/EKS screenshots and root images (`screenshots/`, `*.JPG`, `*.png`).
- Real AWS account IDs, ARNs, VPC IDs, subnet IDs, security-group identifiers and legacy public IPs.
- Personal local paths, local usernames, OpenCode session IDs and checkpoint/recovery documents (`AGENTS.md`, `MASTER_PROMPT.md`, `PROJECT_STATE.md`, `SESSION_HANDOFF.md`, `CHANGELOG.md`, `DECISIONS.md`, `DEPLOYMENT_STATUS.md`, `PROJECT_STATUS.md`, `RECOVERY_GUIDE.md`, `main/AGENTS.md`).
- Legacy scripts (`deploy.ps1`, `deploy_with_screenshots.ps1`), `infrastructure/`, `dockerfiles/`, `main/`, `git-filter-repo`.
- Local environments and build output (`backend/.venv/`, `frontend/node_modules/`, `frontend/dist/`, caches, test reports, `*.db`, `*.sqlite*`, `.env*` except `.env.example`).
- Credentials, tokens, private keys and other private data.

The original branches and commits are preserved locally and in the offline
backup. The old unsafe `main` is preserved as `legacy/main-unsafe`; the old
feature branch remains `feature/multicloud-platform`; the safety snapshot remains
`safety/snapshot-20261226`.

## 3. Security and sensitive-data scan

- **gitleaks 8.30.1** (`gitleaks detect --no-git --source <release tree> --config .gitleaks.toml`): **no leaks found** (exit 0).
- **Custom regex scan** across all 129 files: **0** matches for the real AWS account ID, VPC/subnet/security-group IDs, legacy public IP, local Windows paths, local username, OpenCode session IDs, real AWS keys, GitHub/Google/Slack/OpenAI tokens, JWTs or real private keys.
- Remaining matches are public test/development placeholders only: Canonical Ubuntu AMI owner ID `099720109477`, test account IDs `123456789012`/`999999999999`, test ARN `arn:aws:iam::123456789012:user/test`, test IP `203.0.113.5`, `example.com` emails, fake PEM blocks containing `FAKE`, the public AWS documentation placeholder keys, and the explicitly labelled local Docker Compose development password.
- `.gitleaks.toml` allowlists only those public fixtures; it does **not** allowlist `infrastructure/`, `screenshots/` or any legacy artifact path.
- No `node_modules`, `dist`, `.venv`, caches, database files, `.env` files (only `.env.example`), binaries, LFS objects, screenshots, Terraform state, logs or config dumps are present.
- `.gitattributes` contains only `*.exe` and `*.zip` LFS rules; `git check-attr filter` reports `unspecified` for source, docs and config; `git lfs ls-files` is empty.
- No merge-conflict markers (`<<<<<<<` / `>>>>>>>`) are present.

## 4. Verification evidence (local)

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `python -m pytest` (from `backend/`) | **169 passed** |
| Backend lint | `python -m ruff check app tests` | **All checks passed** |
| Python audit | `python -m pip_audit -r requirements.txt` | **No known vulnerabilities found** |
| Alembic smoke | `alembic upgrade head` on throwaway SQLite | **0001_initial applied** |
| Frontend typecheck | `npm run typecheck` | **passed** |
| Frontend unit tests | `npm test` | **4 files, 23 passed** |
| Frontend build | `npm run build` | **built** (`dist/index.html`, CSS, JS) |
| Browser E2E | `npm run e2e` | **6 passed** (Chromium, dev + production-config servers) |
| npm audit | `npm audit --omit=dev --audit-level=high` | **0 vulnerabilities** |
| Secret scan | `gitleaks detect --no-git` with `.gitleaks.toml` | **no leaks found** |
| Localhost check | `http://localhost:5173/`, `/login`, `/api/health` | **HTTP 200**; health `ready: true`, `database: ok`, `catalog_version: 2026-12-26.1` |
| Docker build | `docker build` | **Not run locally** - Docker CLI unavailable; CI `docker-build` job configured |
| Live cloud/Render | - | **Not performed** - no credentials, no deployment, no paid services |

## 5. Render readiness

- `render.yaml` defines **one free Render web service** (`multicloud-control-center`), runtime `docker`, plan `free`, region `oregon`, branch `main`, root `Dockerfile`, health check `/api/health`, `autoDeploy: true`.
- All secrets use `sync: false`; no secret values are stored in the repository.
- No databases, VMs, clusters, Terraform resources or paid services are created by the blueprint.
- Supabase PostgreSQL setup, OAuth callback URLs and the production environment-variable checklist are documented in `docs/RENDER_DEPLOYMENT.md` and `docs/DEPLOYMENT_GUIDE.md`.
- **Branch/config change required:** push the clean `main` branch to GitHub and select `main` when creating the Render Blueprint. The clean `feature/public-showcase` branch has identical code for review.
- **Important:** the existing remote `main` has unrelated legacy history. A normal `git push origin main` will be rejected; replacing remote `main` would require a force-push, which is destructive to remote history and requires explicit user approval. Do not force-push without that approval.

## 6. Approval gate

Before pushing:

1. Review the clean branches and this manifest.
2. Explicitly authorize the push.
3. For the feature branch only: `git push -u origin feature/public-showcase`.
4. For clean `main`: decide explicitly how to handle the existing remote `main` history (new repository, coordinated history replacement, or another approach). Do not force-push without explicit approval.
5. Deployment to Render, Supabase/OAuth setup, paid services and LinkedIn publication each require separate explicit authorization.

## Appendix - full file manifest (129 files)

- `.dockerignore`
- `.gitattributes`
- `.github/workflows/ci.yml`
- `.gitignore`
- `.gitleaks.toml`
- `Dockerfile`
- `PUBLICATION_MANIFEST.md`
- `README.md`
- `backend/.dockerignore`
- `backend/Dockerfile`
- `backend/alembic.ini`
- `backend/app/__init__.py`
- `backend/app/auth/__init__.py`
- `backend/app/auth/oauth.py`
- `backend/app/auth/routes.py`
- `backend/app/auth/service.py`
- `backend/app/config.py`
- `backend/app/db.py`
- `backend/app/errors.py`
- `backend/app/logging_config.py`
- `backend/app/models.py`
- `backend/app/observability.py`
- `backend/app/policies/__init__.py`
- `backend/app/policies/catalog.py`
- `backend/app/policies/engine.py`
- `backend/app/providers/__init__.py`
- `backend/app/providers/aws.py`
- `backend/app/providers/base.py`
- `backend/app/providers/gcp.py`
- `backend/app/providers/oci.py`
- `backend/app/providers/util.py`
- `backend/app/routes/__init__.py`
- `backend/app/routes/credentials.py`
- `backend/app/routes/executive.py`
- `backend/app/routes/health.py`
- `backend/app/routes/instances.py`
- `backend/app/routes/meta.py`
- `backend/app/routes/providers.py`
- `backend/app/schemas.py`
- `backend/app/security/__init__.py`
- `backend/app/security/crypto.py`
- `backend/app/security/ratelimit.py`
- `backend/app/security/tokens.py`
- `backend/app/services/audit.py`
- `backend/app/services/credentials.py`
- `backend/app/services/executive.py`
- `backend/app/services/health.py`
- `backend/app/services/provisioning.py`
- `backend/app/version.py`
- `backend/migrations/env.py`
- `backend/migrations/script.py.mako`
- `backend/migrations/versions/0001_initial_initial_schema.py`
- `backend/pyproject.toml`
- `backend/requirements-dev.txt`
- `backend/requirements.txt`
- `backend/scripts/e2e_server.py`
- `backend/scripts/start.sh`
- `backend/tests/conftest.py`
- `backend/tests/fakes.py`
- `backend/tests/test_auth.py`
- `backend/tests/test_credentials.py`
- `backend/tests/test_crypto.py`
- `backend/tests/test_instances.py`
- `backend/tests/test_isolation.py`
- `backend/tests/test_meta_static.py`
- `backend/tests/test_observability_executive.py`
- `backend/tests/test_policy.py`
- `backend/tests/test_provider_aws.py`
- `backend/tests/test_provider_contract.py`
- `backend/tests/test_provider_gcp.py`
- `backend/tests/test_provider_oci.py`
- `backend/tests/test_provisioning.py`
- `docker-compose.yml`
- `docs/ARCHITECTURE.md`
- `docs/AWS_SETUP.md`
- `docs/BACKUP_RESTORE.md`
- `docs/DEPLOYMENT_GUIDE.md`
- `docs/FREE_TIER_POLICY.md`
- `docs/GCP_SETUP.md`
- `docs/MONITORING_GUIDE.md`
- `docs/OCI_SETUP.md`
- `docs/RELEASE_NOTES.md`
- `docs/RENDER_DEPLOYMENT.md`
- `docs/SECURITY.md`
- `docs/TROUBLESHOOTING.md`
- `docs/USER_GUIDE.md`
- `frontend/.env.example`
- `frontend/.gitignore`
- `frontend/e2e/app.spec.ts`
- `frontend/e2e/helpers.ts`
- `frontend/e2e/production.spec.ts`
- `frontend/index.html`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/playwright.config.ts`
- `frontend/public/favicon.svg`
- `frontend/scripts/run-e2e-server.mjs`
- `frontend/src/App.tsx`
- `frontend/src/api.ts`
- `frontend/src/auth.tsx`
- `frontend/src/components/ErrorBoundary.tsx`
- `frontend/src/components/Layout.tsx`
- `frontend/src/components/PolicyDecisionView.tsx`
- `frontend/src/components/ui.tsx`
- `frontend/src/format.ts`
- `frontend/src/main.tsx`
- `frontend/src/pages/Audit.tsx`
- `frontend/src/pages/CreateInstance.tsx`
- `frontend/src/pages/Dashboard.tsx`
- `frontend/src/pages/Executive.tsx`
- `frontend/src/pages/Help.tsx`
- `frontend/src/pages/InstanceDetail.tsx`
- `frontend/src/pages/Instances.tsx`
- `frontend/src/pages/Landing.tsx`
- `frontend/src/pages/Login.tsx`
- `frontend/src/pages/Policy.tsx`
- `frontend/src/pages/Profile.tsx`
- `frontend/src/pages/Providers.tsx`
- `frontend/src/styles.css`
- `frontend/src/test/api.test.ts`
- `frontend/src/test/app.test.tsx`
- `frontend/src/test/executive.test.tsx`
- `frontend/src/test/format.test.ts`
- `frontend/src/test/setup.ts`
- `frontend/src/types.ts`
- `frontend/src/vite-env.d.ts`
- `frontend/tsconfig.json`
- `frontend/vite.config.ts`
- `render.yaml`
