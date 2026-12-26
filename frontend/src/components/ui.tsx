import type { ReactNode } from "react";

import { humanize } from "../format";

export function Badge({
  tone = "neutral",
  children,
  title,
}: {
  tone?: "ok" | "warn" | "danger" | "neutral" | "info";
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={`badge badge-${tone}`} title={title}>
      {children}
    </span>
  );
}

export function StateBadge({ value }: { value: string }) {
  const upper = value.toUpperCase();
  let tone: "ok" | "warn" | "danger" | "neutral" | "info" = "neutral";
  if (["RUNNING", "VALIDATED", "SUCCESS", "VERIFIED", "ELIGIBLE", "ACCEPTED", "AVAILABLE"].includes(upper)) tone = "ok";
  else if (["PENDING", "STARTING", "STOPPING", "REBOOTING", "REQUIRES_VERIFICATION", "POTENTIALLY_CHARGEABLE"].includes(upper)) tone = "warn";
  else if (["FAILED", "FAILURE", "BLOCKED", "INELIGIBLE", "INVALID", "TERMINATED", "ERROR"].includes(upper)) tone = "danger";
  else if (upper === "STOPPED") tone = "neutral";
  return <Badge tone={tone}>{humanize(value)}</Badge>;
}

export function ProviderBadge({ provider }: { provider: string }) {
  return <span className={`provider-badge provider-${provider}`}>{provider.toUpperCase()}</span>;
}

export function Alert({
  tone = "info",
  title,
  children,
}: {
  tone?: "info" | "success" | "warning" | "danger";
  title?: string;
  children?: ReactNode;
}) {
  return (
    <div className={`alert alert-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      {title ? <strong className="alert-title">{title}</strong> : null}
      {children ? <div className="alert-body">{children}</div> : null}
    </div>
  );
}

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Alert tone="danger" title="Something went wrong">
      <p>{message}</p>
      {onRetry ? (
        <button type="button" className="btn btn-secondary btn-small" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </Alert>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty-state">
      <h3>{title}</h3>
      {children ? <div>{children}</div> : null}
    </div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="page-header">
      <div>
        {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
        <h1>{title}</h1>
        {description ? <p className="page-description">{description}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

export function Card({
  title,
  subtitle,
  actions,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {title || actions ? (
        <div className="card-header">
          <div>
            {title ? <h2>{title}</h2> : null}
            {subtitle ? <p className="card-subtitle">{subtitle}</p> : null}
          </div>
          {actions ? <div className="card-actions">{actions}</div> : null}
        </div>
      ) : null}
      <div className="card-body">{children}</div>
    </section>
  );
}

export function KeyValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="kv">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export function DemoNotice() {
  return (
    <Alert tone="warning" title="Demo data">
      Records labelled <strong>DEMO DATA</strong> are simulated locally for exploration only. They are not real cloud
      resources, no cloud provider is contacted for them, and actions on them never reach a provider API.
    </Alert>
  );
}
