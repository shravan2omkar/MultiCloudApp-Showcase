import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { ProvidersStatus } from "../types";

export function AuthShell({
  eyebrow = "Secure self-service workspace",
  title,
  subtitle,
  children,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="auth-page">
      <main className="auth-card auth-card-wide">
        <Link to="/" className="brand brand-link auth-brand" aria-label="MultiCloud Control Center home">
          <img src="/favicon.svg" alt="" width={36} height={36} />
          <div>
            <span className="brand-name">MultiCloud</span>
            <span className="brand-sub">Control Center</span>
          </div>
        </Link>
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        {subtitle ? <p className="muted auth-subtitle">{subtitle}</p> : null}
        {children}
        <p className="auth-footnote small muted">
          <Link to="/">← Back to overview</Link>
          <span>Encrypted credentials · CSRF protection · Isolated workspaces</span>
        </p>
      </main>
    </div>
  );
}

export function OAuthButtons({
  providers,
  oauthLoginUrl,
  nextPath = "/app",
  showWhenUnconfigured = true,
}: {
  providers: ProvidersStatus;
  oauthLoginUrl: (provider: "google" | "github", next?: string) => string;
  nextPath?: string;
  showWhenUnconfigured?: boolean;
}) {
  const anyConfigured = providers.google || providers.github;
  if (!anyConfigured && !showWhenUnconfigured) return null;

  return (
    <div className="oauth-block">
      <div className="divider">
        <span>{anyConfigured ? "or continue with" : "OAuth providers"}</span>
      </div>
      <div className="auth-providers">
        {providers.google ? (
          <a className="btn btn-secondary btn-block" href={oauthLoginUrl("google", nextPath)}>
            Continue with Google
          </a>
        ) : (
          <button type="button" className="btn btn-secondary btn-block" disabled>
            Google sign-in not configured
          </button>
        )}
        {providers.github ? (
          <a className="btn btn-secondary btn-block" href={oauthLoginUrl("github", nextPath)}>
            Continue with GitHub
          </a>
        ) : (
          <button type="button" className="btn btn-secondary btn-block" disabled>
            GitHub sign-in not configured
          </button>
        )}
      </div>
    </div>
  );
}
