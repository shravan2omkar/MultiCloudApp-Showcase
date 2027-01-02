import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { errorMessage } from "../api";
import { useAuth } from "../auth";
import { AuthShell, OAuthButtons } from "../components/AuthShell";
import { Alert, LoadingState } from "../components/ui";

const OAUTH_ERRORS: Record<string, string> = {
  oauth_denied: "Sign-in was cancelled or denied by the provider.",
  oauth_failed: "The provider sign-in could not be completed. Please try again.",
  state_invalid: "The sign-in session was invalid or expired. Please try again.",
  email_unverified: "Your account email must be verified with the provider before signing in.",
  oauth_not_configured: "This sign-in provider is not configured on this server.",
};

export default function LoginPage() {
  const {
    loading,
    authenticated,
    providers,
    passwordAuthEnabled,
    registrationEnabled,
    devLogin,
    showcaseLogin,
    showcaseModeEnabled,
    oauthLoginUrl,
    loginWithPassword,
  } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [showcaseSubmitting, setShowcaseSubmitting] = useState(false);
  const [devSubmitting, setDevSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const oauthError = searchParams.get("error");
  const resetComplete = searchParams.get("reset") === "1";
  const stateFrom = (location.state as { from?: string } | null)?.from;
  const nextPath = stateFrom && stateFrom.startsWith("/") && !stateFrom.startsWith("//") ? stateFrom : "/app";

  if (!loading && authenticated) {
    return <Navigate to={nextPath} replace />;
  }

  async function handleShowcaseLogin() {
    setError(null);
    setShowcaseSubmitting(true);
    try {
      await showcaseLogin();
      navigate(nextPath, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setShowcaseSubmitting(false);
    }
  }

  async function handlePasswordLogin(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginWithPassword(email.trim(), password);
      navigate(nextPath, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDevLogin(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setDevSubmitting(true);
    try {
      await devLogin(email.trim(), name.trim() || email.split("@")[0] || "Dev User");
      navigate(nextPath, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setDevSubmitting(false);
    }
  }

  const anySignInMethod =
    passwordAuthEnabled || providers.google || providers.github || providers.dev || showcaseModeEnabled;

  return (
    <AuthShell
      title="Sign in"
      subtitle={
        <>
          Use your email and password, a configured OAuth provider, or the read-only public demo. Every account gets
          an isolated workspace with AES-256-GCM encrypted cloud credentials.
        </>
      }
    >
      {resetComplete ? (
        <Alert tone="success" title="Password updated">
          Your password was reset and existing sessions were revoked. Sign in with your new password.
        </Alert>
      ) : null}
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
          {passwordAuthEnabled ? (
            <form onSubmit={handlePasswordLogin} className="form-stack auth-primary-form" aria-label="Email and password sign-in">
              <label className="field">
                <span>Email address</span>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Password</span>
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  placeholder="Your password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </label>
              <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
                {submitting ? "Signing in…" : "Sign in securely"}
              </button>
              <div className="auth-inline-links small">
                <Link to="/forgot-password">Forgot password?</Link>
                {registrationEnabled ? <Link to="/register">Create a free account</Link> : null}
              </div>
            </form>
          ) : (
            <Alert tone="warning" title="Password sign-in disabled">
              Email/password sign-in is disabled on this server. Use a configured OAuth provider or the read-only
              public demo.
            </Alert>
          )}

          <OAuthButtons providers={providers} oauthLoginUrl={oauthLoginUrl} nextPath={nextPath} />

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
                <button type="submit" className="btn btn-primary btn-block" disabled={devSubmitting}>
                  {devSubmitting ? "Signing in…" : "Sign in locally"}
                </button>
              </form>
            </div>
          ) : null}

          {showcaseModeEnabled ? (
            <div className="showcase-login">
              <div className="divider">
                <span>Public showcase</span>
              </div>
              <Alert tone="info" title="Read-only demo workspace">
                Explore this deployment with clearly labelled <strong>DEMO</strong> sample records. This is not an
                account sign-in: no real cloud account is connected, no credentials are requested, and changes are
                disabled.
              </Alert>
              <button
                type="button"
                className="btn btn-primary btn-block"
                onClick={() => void handleShowcaseLogin()}
                disabled={showcaseSubmitting}
              >
                {showcaseSubmitting ? "Opening showcase…" : "Explore read-only showcase"}
              </button>
            </div>
          ) : null}

          {!anySignInMethod ? (
            <Alert tone="warning" title="No sign-in method configured">
              Password sign-in is disabled and no OAuth provider is configured on this deployment. Ask the operator to
              enable email/password sign-in or configure Google/GitHub OAuth.
            </Alert>
          ) : null}
        </>
      )}
    </AuthShell>
  );
}
