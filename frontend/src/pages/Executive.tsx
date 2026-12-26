import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { Alert, Badge, Card, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { formatDate, providerLabel } from "../format";
import type { DataBasis, ExecutiveChart, ExecutiveMetric, ExecutiveOverview } from "../types";

const WINDOW_LABELS: Record<string, string> = {
  "24h": "24 hours",
  "7d": "7 days",
  "30d": "30 days",
  all: "All time",
};

function basisLabel(basis: DataBasis): { text: string; tone: "ok" | "warn" | "neutral" } {
  if (basis === "demo") return { text: "DEMO", tone: "warn" };
  if (basis === "unavailable") return { text: "UNAVAILABLE", tone: "neutral" };
  return { text: "LIVE", tone: "ok" };
}

function formatMetricValue(metric: ExecutiveMetric): string {
  if (metric.value === null || metric.value === undefined) return "—";
  if (typeof metric.value === "boolean") return metric.value ? "Yes" : "No";
  if (metric.unit === "timestamp" && typeof metric.value === "string") {
    return formatDate(metric.value);
  }
  if (typeof metric.value === "number") {
    const formatted = Number.isInteger(metric.value)
      ? metric.value.toLocaleString()
      : metric.value.toLocaleString(undefined, { maximumFractionDigits: 2 });
    if (metric.unit === "%") return `${formatted}%`;
    if (metric.unit === "ms") return `${formatted} ms`;
    if (metric.unit === "seconds") return `${formatted} s`;
    return formatted;
  }
  return String(metric.value);
}

function formatMetricUnit(metric: ExecutiveMetric): string {
  if (metric.value === null || metric.value === undefined) return "";
  if (typeof metric.value === "number" && ["%", "ms", "seconds"].includes(metric.unit)) return "";
  return metric.unit;
}

function MetricCard({ metric }: { metric: ExecutiveMetric }) {
  const basis = basisLabel(metric.data_basis);
  const displayValue = formatMetricValue(metric);
  return (
    <article className="exec-metric" aria-label={`${metric.label}: ${displayValue}`}>
      <div className="exec-metric-head">
        <h3>{metric.label}</h3>
        <Badge tone={basis.tone} title={`Data basis: ${metric.data_basis}`}>
          {basis.text}
        </Badge>
      </div>
      <p className="exec-metric-value">
        {displayValue}
        {formatMetricUnit(metric) ? <span className="exec-metric-unit"> {formatMetricUnit(metric)}</span> : null}
      </p>
      {metric.note ? <p className="exec-metric-note">{metric.note}</p> : null}
      <dl className="exec-metric-meta">
        <div>
          <dt>Definition</dt>
          <dd>{metric.definition}</dd>
        </div>
        <div>
          <dt>Source</dt>
          <dd>{metric.source}</dd>
        </div>
        <div>
          <dt>As of</dt>
          <dd>{formatDate(metric.as_of)}</dd>
        </div>
      </dl>
    </article>
  );
}

function BarChart({ chart }: { chart: ExecutiveChart }) {
  const maxValue = Math.max(...chart.items.map((item) => item.value), 0);
  const total = chart.items.reduce((sum, item) => sum + item.value, 0);
  return (
    <div className="exec-chart">
      <div className="exec-chart-head">
        <h3>{chart.title}</h3>
        <p className="small muted">{chart.description}</p>
      </div>
      {chart.items.length === 0 || total === 0 ? (
        <EmptyState title="No data for this selection yet" />
      ) : (
        <ul className="bar-chart" aria-label={`${chart.title} (${chart.unit})`}>
          {chart.items.map((item) => {
            const width = maxValue > 0 ? Math.max(2, Math.round((item.value / maxValue) * 100)) : 0;
            return (
              <li
                key={item.label}
                className="bar-row"
                aria-label={`${item.label}: ${item.value.toLocaleString()} ${chart.unit}`}
              >
                <span className="bar-label">{item.label}</span>
                <span className="bar-track" aria-hidden="true">
                  <span className="bar-fill" style={{ width: `${width}%` }} />
                </span>
                <span className="bar-value">{item.value.toLocaleString()}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export default function ExecutivePage() {
  const [windowKey, setWindowKey] = useState("7d");
  const [provider, setProvider] = useState("all");
  const [data, setData] = useState<ExecutiveOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ window: windowKey, provider });
      setData(await apiFetch<ExecutiveOverview>(`/api/executive/overview?${params.toString()}`));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [windowKey, provider]);

  useEffect(() => {
    void load();
  }, [load]);

  const windows = data?.filters?.windows ?? ["24h", "7d", "30d", "all"];
  const providers = data?.filters?.providers ?? ["all", "aws", "gcp", "oci"];

  return (
    <div className="page executive-page">
      <PageHeader
        eyebrow="Executive Command Center"
        title="Executive Command Center"
        description="A tenant-scoped view of operations, reliability, security, cost governance, automation and deployment posture. Every metric names its source, definition and timestamp, and marks unavailable external data instead of estimating it."
        actions={
          <>
            <Link to="/app" className="btn btn-secondary">
              Operational dashboard
            </Link>
            <button type="button" className="btn btn-primary" onClick={() => void load()} disabled={loading}>
              {loading ? "Refreshing…" : "Refresh"}
            </button>
          </>
        }
      />

      <Card
        title="Filters & reporting window"
        subtitle="Filters apply to tenant audit, operation and inventory-derived metrics. Readiness and process metrics always describe the current state."
        className="exec-filter-card"
      >
        <div className="exec-filters">
          <fieldset className="exec-window-group">
            <legend>Time window</legend>
            <div className="segmented-control" role="group" aria-label="Time window">
              {windows.map((item) => (
                <button
                  key={item}
                  type="button"
                  className={`segment ${windowKey === item ? "segment-active" : ""}`}
                  aria-pressed={windowKey === item}
                  onClick={() => setWindowKey(item)}
                >
                  {WINDOW_LABELS[item] ?? item}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="field exec-provider-filter">
            <span>Provider</span>
            <select value={provider} onChange={(event) => setProvider(event.target.value)}>
              {providers.map((item) => (
                <option key={item} value={item}>
                  {item === "all" ? "All providers" : providerLabel(item)}
                </option>
              ))}
            </select>
          </label>
        </div>
        {data ? (
          <p className="small muted exec-meta" role="status">
            Generated {formatDate(data.generated_at)} · Environment {data.environment} · Release {data.release} · App
            v{data.app_version} · Policy catalog {data.catalog_version}
          </p>
        ) : null}
      </Card>

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading && !data ? (
        <LoadingState label="Loading Executive Command Center…" />
      ) : data ? (
        <div aria-busy={loading} className="exec-body">
          {data.demo_mode_enabled ? (
            <Alert tone="info" title="Data basis">
              Metrics labelled <strong>LIVE</strong> come from persisted tenant data or the running worker.{" "}
              <strong>DEMO</strong> metrics count clearly labelled simulated records.{" "}
              <strong>UNAVAILABLE</strong> means an external integration (billing, incident management) is not
              connected and no value is estimated.
            </Alert>
          ) : null}

          <nav className="exec-jump" aria-label="Executive section navigation">
            {data.sections.map((section) => (
              <a key={section.id} href={`#exec-${section.id}`}>
                {section.title}
              </a>
            ))}
          </nav>

          {data.sections.map((section) => (
            <section
              key={section.id}
              id={`exec-${section.id}`}
              className="exec-section"
              aria-labelledby={`exec-${section.id}-title`}
            >
              <div className="exec-section-head">
                <div>
                  <h2 id={`exec-${section.id}-title`}>{section.title}</h2>
                  <p className="muted small">{section.description}</p>
                </div>
              </div>
              {section.metrics.length > 0 ? (
                <div className="exec-metric-grid">
                  {section.metrics.map((metric) => (
                    <MetricCard key={metric.id} metric={metric} />
                  ))}
                </div>
              ) : (
                <EmptyState title="No metrics in this section" />
              )}
              {section.charts.length > 0 ? (
                <div className="grid grid-2 exec-chart-grid">
                  {section.charts.map((chart) => (
                    <Card key={chart.id} className="exec-chart-card">
                      <BarChart chart={chart} />
                    </Card>
                  ))}
                </div>
              ) : null}
            </section>
          ))}
        </div>
      ) : null}
    </div>
  );
}
