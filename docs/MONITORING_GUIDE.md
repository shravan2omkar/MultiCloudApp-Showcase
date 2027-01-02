# Monitoring & Observability Guide

This guide describes what the application measures, how to verify it, and how to
connect optional external services. **Every external integration is optional and
disabled by default.** When an integration is not configured the app behaves
normally and reports it as unconfigured; no request ever fails because a
monitoring service is missing.

> Nothing in this guide requires a paid plan. Sentry and Better Stack both have
> free tiers, but enabling them is an operator decision. No account, DSN or token
> is stored in this repository.

## 1. Health and readiness endpoints

| Endpoint | Purpose | Touches database? | Success |
| --- | --- | --- | --- |
| `GET /health` | Liveness. Proves the process is serving HTTP. | No | `200` |
| `GET /ready` | Readiness. Checks database connectivity (`SELECT 1`) and required tables. | Yes | `200` ready / `503` degraded |
| `GET /api/ready` | Same as `/ready` under the API prefix. | Yes | `200` / `503` |
| `GET /api/health` | Backwards-compatible alias of readiness (used by `render.yaml`). | Yes | `200` / `503` |

All four are unauthenticated, return `Cache-Control: no-store`, and are excluded
from request metrics and request logs so probes do not drown real traffic.

Liveness (`/health`) never depends on the database, Sentry, the log drain or any
cloud provider. Readiness returns `503` with `"ready": false` when the database
is unreachable or when required tables are missing (for example if migrations
did not run). It never includes connection strings, credentials or stack traces.

Example `/ready` response (trimmed):

```json
{
  "status": "ok",
  "ready": true,
  "version": "2.0.0",
  "release": "unknown",
  "environment": "production",
  "database": "ok",
  "checks": {
    "database": { "status": "ok" },
    "schema": { "status": "ok", "missing_tables": [] }
  },
  "monitoring": {
    "sentry": { "configured": false, "reason": "not_configured" },
    "log_drain": { "configured": false }
  }
}
```

## 2. Structured logging and request correlation

- Every log line written by the app is JSON (`ts`, `level`, `logger`, `message`,
  plus structured fields and optional `exception`).
- Each request receives a request ID. If the caller sends `X-Request-Id` or
  `X-Correlation-Id` it is reused (bounded/sanitised); otherwise one is
  generated. Both `X-Request-Id` and `X-Correlation-Id` are returned on the
  response.
- Request log entries include method, path, status, duration and request ID —
  never request bodies, cookies, authorization headers or credentials.
- Log fields whose key contains `password`, `secret`, `token`, `private_key`,
  `passphrase`, `authorization`, `cookie`, `credential`, `service_account_json`
  or `confirmation_token` are replaced with `<redacted>` before formatting.
- Noisy SDK loggers (`botocore`, `boto3`, `urllib3`, `google.auth`,
  `google.api_core`) are pinned to `WARNING`.

## 3. In-process request metrics

The Executive Command Center reads a small, bounded, thread-safe metrics
registry for the **current process only** (`scope: "current_process"`). It
records request count, status classes (`2xx`/`3xx`/`4xx`/`5xx`), server error
rate, latency percentiles (`avg`, `p50`, `p95`, `p99`, `max` over the last 2000
samples) and per-route totals (top 50 routes). It never stores bodies, headers,
IP addresses or user identifiers.

Because Render's free service runs one Gunicorn worker by default, these numbers
describe the whole instance. If you raise `GUNICORN_WORKERS`, each worker keeps
its own registry and the Executive view reflects only the worker that served the
request. The registry resets on restart/spin-down; it is not a historical time
series.

## 4. Optional: Sentry error reporting

Set these environment variables in Render (or locally):

| Variable | Required | Notes |
| --- | --- | --- |
| `SENTRY_DSN` | yes to enable | Project DSN from Sentry. Leave unset to disable. |
| `SENTRY_TRACES_SAMPLE_RATE` | optional | `0.0`–`1.0`, default `0.0`. Keep low on free plans. |
| `APP_RELEASE` | optional | Release label attached to events. Falls back to `RENDER_GIT_COMMIT`, then `unknown`. |

Behaviour:

- `send_default_pii=False`.
- A `before_send` hook removes request bodies, cookies, sensitive headers
  (`Authorization`, `Cookie`, `Set-Cookie`, `X-CSRF-Token`, `X-Request-Id`),
  query strings and any field whose key looks sensitive.
- Unexpected server errors are captured with the request ID as a tag.
- If the SDK is missing or initialisation fails, the app logs a warning and
  continues without error reporting. `/ready` reports `sentry.configured: false`
  and the reason (`not_configured`, `sdk_not_installed`, `init_failed`).

## 5. Optional: log drain (for example Better Stack Logs)

Set both variables to enable the asynchronous NDJSON drain:

| Variable | Required | Notes |
| --- | --- | --- |
| `LOG_DRAIN_URL` | yes to enable | HTTPS ingest endpoint that accepts `application/x-ndjson` with a bearer token. |
| `LOG_DRAIN_TOKEN` | yes to enable | Source/ingest token. Sent only in the `Authorization` header. |

Behaviour:

- Lines are formatted by the same redacting JSON formatter as stdout.
- Batches are shipped on a daemon thread every ~2 seconds with a 3-second
  timeout. A slow or unreachable drain never blocks a request.
- The buffer is bounded (500 lines). When full or when an upload fails, lines
  are **dropped** rather than blocking the app. Upload errors are never logged
  from inside the handler (to avoid recursion).
- If only one of the two variables is set, the drain stays disabled and
  `/ready` reports `log_drain.configured: false`.

## 6. Render-native monitoring

- **Health check path**: `render.yaml` uses `/api/health` (readiness). Render
  restarts/replaces an instance that fails the check.
- **Logs**: Render dashboard → service → Logs. Lines are JSON and already
  redacted.
- **Metrics**: Render shows CPU/memory/bandwidth for the service. The app does
  not fabricate infrastructure metrics; the Executive Command Center labels
  process metrics as `LIVE` and external business metrics as `UNAVAILABLE`.
- **Free plan caveat**: free web services spin down after inactivity. The first
  request after idle is a cold start; uptime measured by an external pinger will
  reflect that spin-down.

## 7. Executive Command Center data contract

`GET /api/executive/overview?window=7d&provider=all` (authenticated) returns
seven sections: business overview, reliability, multi-cloud operations,
security & governance, cost governance, automation & productivity, and
deployment & incidents.

Every metric carries `id`, `label`, `value`, `unit`, `definition`, `source`,
`as_of` and `data_basis`:

- `live` — derived from tenant-scoped persisted records, server configuration or
  the in-process metrics registry.
- `demo` — derived only from clearly labelled demo records.
- `unavailable` — no trustworthy source is connected. `value` is `null` and the
  UI shows `—` with an explanation. No estimates are invented.

Metrics that are intentionally `unavailable` until an external integration
exists: `cloud_spend_month_to_date`, `estimated_savings`,
`manual_effort_saved_hours`, `deployment_timestamp`, `incident_tracker`.

Supported filters: `window` in `24h`, `7d`, `30d`, `all`; `provider` in `all`,
`aws`, `gcp`, `oci`. Invalid values return `400` with code `invalid_filter`.

## 8. Verifying locally

```bash
curl -i http://127.0.0.1:5000/health
curl -i http://127.0.0.1:5000/ready
curl -i http://127.0.0.1:5000/api/health
```

The Playwright production-configuration spec (`frontend/e2e/production.spec.ts`)
asserts the status codes, security headers, correlation headers and that
`/ready` reports monitoring as unconfigured when the optional variables are
unset.

## 9. Persisted monitoring telemetry and incident detection

Migration `0003_public_product_platform` adds bounded telemetry tables. The
request middleware records aggregate per-route/per-minute buckets (counts, status
classes, latency histogram). It never stores request bodies, query strings, IP
addresses, cookies or user identifiers. Probe routes (`/health`, `/ready`,
`/api/ready`, `/api/health`) are excluded.

Authenticated endpoints (also readable by the read-only showcase tenant):

| Endpoint | Purpose |
| --- | --- |
| `GET /api/monitoring/overview?window=1h\|6h\|24h\|7d` | Full monitoring payload used by the in-app Monitoring page |
| `GET /api/monitoring/history` | Persisted minute buckets for the selected window |
| `GET /api/monitoring/incidents` | Open and resolved deterministic incidents |
| `GET /api/monitoring/coverage` | Per-signal coverage labels (`LIVE`, `UNVERIFIED`, `NOT CONFIGURED`, `UNAVAILABLE`) |

The overview includes request totals, status classes, error rates, approximate
histogram percentiles for the window, current-process live metrics,
database/readiness probe latency, aggregate auth event counts (no identities),
resource usage for the process, deployment/process-start observations, recent
redacted exception metadata, and the coverage matrix.

Incident detection is deterministic and threshold-based, not AI-generated:

- 5xx error-rate spikes, latency regressions and unhandled exceptions create
  incidents with measured evidence and a recommended diagnostic step.
- Recovery is marked only after a clean observation window; incidents keep
  `evidence_type: "measured_telemetry"` and `ai_hypothesis: false`.
- Alert transport (email/pager/webhook) is **not configured** and is reported as
  `NOT CONFIGURED`; no external uptime checker or Render API integration exists.
- When the database probe fails, the overview stays available and reports the
  failure type without leaking connection strings.

The React page `/app/monitoring` calls `GET /api/monitoring/overview` directly
and shows the returned status labels; it does not simulate metrics or use timers
to fabricate values.

## 10. Sizing and retention notes

- Telemetry tables are pruned to the configured retention window (default 8 days
  for request buckets, 365 days for aggregate analytics events) so the free
  PostgreSQL tier is not exhausted.
- In-process latency samples and per-route counters reset on restart/spin-down;
  persisted buckets survive restarts once written.
- No paid APM, managed logging or monitoring subscription is required. Sentry
  and the log drain remain optional and disabled unless configured by the
  operator.
