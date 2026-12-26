# Release Notes

## 2.0.0 — Unreleased (prepared, not yet deployed)

> This release is published on the independent orphan branches `main` and
> `feature/public-showcase` in the public showcase repository, which contain
> identical application code. It has **not** been deployed to Render yet.
> Deployment-specific notes (live URL, deploy timestamp, screenshots) will be
> added only after a real, verified deployment.

### Highlights

- **Executive Command Center** (`/app/executive`): seven sections — business
  overview, reliability, multi-cloud operations, security & governance, cost
  governance, automation & productivity, deployment & incidents. Every metric
  carries a definition, source, timestamp and `LIVE` / `DEMO` / `UNAVAILABLE`
  data-basis label. External metrics without a connected source (cloud spend,
  estimated savings, manual effort saved, deployment timestamp, incident
  tracker) are shown as `—` rather than estimated.
- **Observability**: structured JSON logging with redaction, request/correlation
  IDs (`X-Request-Id`, `X-Correlation-Id`), in-process bounded request metrics,
  optional Sentry error reporting with PII scrubbing, optional asynchronous
  NDJSON log drain, and liveness/readiness probes (`/health`, `/ready`,
  `/api/ready`, `/api/health`).
- **Enterprise UI polish**: accessible sidebar with mobile menu and scrim,
  skip-to-content link, keyboard/Escape handling, error boundary, loading /
  empty / error / success states, sourced Executive charts and filters, and
  reduced-motion support.
- **Dashboard enhancements**: real running/stopped counts, region inventory and
  last-sync information alongside clearly labelled demo records.
- **Browser E2E suite**: Playwright/Chromium tests covering public landing,
  protected-route redirects, dev sign-in/out, navigation, demo seed/clear and
  audit trail, Executive sections/filters/unavailable metrics, API failure and
  retry, mobile navigation/overflow, and production-configuration checks.
- **CI**: added a Playwright E2E job alongside backend tests/lint, frontend
  tests/typecheck/build, dependency audits, gitleaks and Docker build.
- **Documentation**: monitoring guide, deployment guide, backup/restore guide,
  release/rollback procedure and publication manifest.

### Security and configuration

- Production guards unchanged: `DEV_AUTH_ENABLED` forbidden in production,
  `SameSite=None` requires secure cookies, required secrets enforced at startup.
- Optional monitoring variables (`SENTRY_DSN`, `SENTRY_TRACES_SAMPLE_RATE`,
  `LOG_DRAIN_URL`, `LOG_DRAIN_TOKEN`, `APP_RELEASE`) are documented in
  `render.yaml` as `sync: false` and are no-ops when unset.
- `.gitattributes` merge-conflict markers resolved; Git LFS limited to `*.exe`
  and `*.zip`; source and docs are not stored in LFS.

### Verification (local)

See [`PUBLICATION_MANIFEST.md`](../PUBLICATION_MANIFEST.md) for the exact
commands, results and security scan evidence. Live cloud provisioning and live
provider flows remain unverified and are covered only by mocked tests.

### Known limitations

- Docker image build is verified in CI only (Docker CLI unavailable on the
  authoring workstation).
- Live provider flows (AWS/GCP/OCI) have not been exercised against real cloud
  accounts.
- Render/Supabase/OAuth and monitoring accounts are not configured yet.
- Legacy artifacts are not included in this release branch. If any old
  credentials were ever real, rotate them in the provider consoles.
