import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, LoadingState } from "../components/ui";

const OAUTH_ERRORS: Record<string, string> = {
  oauth_denied: "Sign-in was cancelled or denied by the provider.",
  oauth_failed: "The provider sign-in could not be completed. Please try again.",
  state_invalid: "The sign-in session was invalid or expired. Please try again.",
  email_unverified: "Your account email must be verified with the provider before signing in.",
  oauth_not_configured: "This sign-in provider is not configured on this server.",
};

export default function LoginPage() {
  const { loading, authenticated, providers, devLogin, oauthLoginUrl } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const oauthError = searchParams.get("error");
  const stateFrom = (location.state as { from?: string } | null)?.from;
  const nextPath = stateFrom && stateFrom.startsWith("/") && !stateFrom.startsWith("//") ? stateFrom : "/app";

  if (!loading && authenticated) {
    return <Navigate to={nextPath} replace />;
  }

  async function handleDevLogin(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await devLogin(email.trim(), name.trim() || email.split("@")[0] || "Dev User");
      navigate(nextPath, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <Link to="/" className="brand brand-link auth-brand">
          <img src="/favicon.svg" alt="" width={36} height={36} />
          <div>
            <span className="brand-name">MultiCloud</span>
            <span className="brand-sub">Control Center</span>
          </div>
        </Link>
        <h1>Sign in</h1>
        <p className="muted">
          Use a verified Google or GitHub account to manage your own encrypted cloud credentials. New accounts are
          created automatically on first verified sign-in, and every account is isolated from every other tenant.
        </p>

        {oauthError ? (
          <Alert tone="danger" title="Sign-in failed">
            {OAUTH_ERRORS[oauthError] ?? "Sign-in could not be completed. Please try again."}
          </Alert>
        ) : null}
        {error ? (
          <Alert tone="danger" title="Could not sign in">
            {error}
          </Alert>
        ) : null}

        {loading ? (
          <LoadingState label="Checking existing session…" />
        ) : (
          <>
            <div className="auth-providers">
              {providers.google ? (
                <a className="btn btn-primary btn-block" href={oauthLoginUrl("google", nextPath)}>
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

            {providers.dev ? (
              <div className="dev-login">
                <div className="divider">
                  <span>Development sign-in</span>
                </div>
                <Alert tone="warning" title="Local development only">
                  This form is disabled in production. It signs in on this server only and creates a local session
                  without contacting an identity provider.
                </Alert>
                <form onSubmit={handleDevLogin} className="form-stack">
                  <label className="field">
                    <span>Email</span>
                    <input
                      type="email"
                      required
                      autoComplete="email"
                      placeholder="owner@example.com"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                    />
                  </label>
                  <label className="field">
                    <span>Display name</span>
                    <input
                      type="text"
                      autoComplete="name"
                      placeholder="Cloud Owner"
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                    />
                  </label>
                  <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
                    {submitting ? "Signing in…" : "Sign in locally"}
                  </button>
                </form>
              </div>
            ) : null}

            {!providers.google && !providers.github && !providers.dev ? (
              <Alert tone="warning" title="No sign-in method configured">
                Ask the deployment operator to configure GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET (or GitHub OAuth) on
                the server. See the README and docs/RENDER_DEPLOYMENT.md.
              </Alert>
            ) : null}
          </>
        )}

        <p className="auth-footnote small muted">
          <Link to="/">← Back to overview</Link>
          <span>Your credentials are encrypted at rest and never shown again.</span>
        </p>
        <p className="small muted demo-public-links">
          Explore without signing in:{" "}
          <Link to="/app/demo">Demo &amp; Architecture</Link> ·{" "}
          <Link to="/app/ai-roadmap">AI Intelligence Roadmap</Link>
        </p>
      </div>
    </div>
  );
}
