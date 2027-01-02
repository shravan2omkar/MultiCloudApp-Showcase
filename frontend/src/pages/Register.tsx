import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { errorMessage } from "../api";
import { useAuth } from "../auth";
import { AuthShell, OAuthButtons } from "../components/AuthShell";
import { Alert, LoadingState } from "../components/ui";

export default function RegisterPage() {
  const {
    loading,
    authenticated,
    passwordAuthEnabled,
    registrationEnabled,
    providers,
    oauthLoginUrl,
    registerAccount,
    showcaseLogin,
    showcaseModeEnabled,
  } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [showcaseSubmitting, setShowcaseSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verificationMessage, setVerificationMessage] = useState<string | null>(null);

  if (!loading && authenticated) {
    return <Navigate to="/app" replace />;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (password.length < 10) {
      setError("Password must be at least 10 characters.");
      return;
    }
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const result = await registerAccount(email.trim(), password, name.trim());
      if (result.email_verification?.message) {
        setVerificationMessage(result.email_verification.message);
      }
      navigate("/app", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleShowcase() {
    setError(null);
    setShowcaseSubmitting(true);
    try {
      await showcaseLogin();
      navigate("/app", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setShowcaseSubmitting(false);
    }
  }

  return (
    <AuthShell
      eyebrow="Self-service onboarding"
      title="Create your account"
      subtitle="Start with your own isolated workspace. Cloud provider credentials are optional and are only ever stored encrypted after you connect them yourself."
    >
      {error ? (
        <Alert tone="danger" title="Could not create account">
          {error}
        </Alert>
      ) : null}
      {verificationMessage ? <Alert tone="info">{verificationMessage}</Alert> : null}

      {loading ? (
        <LoadingState label="Checking your session…" />
      ) : !passwordAuthEnabled || !registrationEnabled ? (
        <>
          <Alert tone="warning" title="Self-service registration unavailable">
            {!passwordAuthEnabled
              ? "Email/password accounts are disabled on this server."
              : "New self-service registrations are disabled on this server."}{" "}
            You can still sign in if you already have an account
            {showcaseModeEnabled ? ", or explore the read-only public demo." : "."}
          </Alert>
          <div className="inline-actions">
            <Link to="/login" className="btn btn-primary">
              Go to sign in
            </Link>
            {showcaseModeEnabled ? (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => void handleShowcase()}
                disabled={showcaseSubmitting}
              >
                {showcaseSubmitting ? "Opening showcase…" : "Explore read-only showcase"}
              </button>
            ) : null}
          </div>
        </>
      ) : (
        <>
          <form onSubmit={handleSubmit} className="form-stack" aria-label="Create account">
            <label className="field">
              <span>Display name (optional)</span>
              <input
                type="text"
                maxLength={120}
                autoComplete="name"
                placeholder="Cloud Owner"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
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
                minLength={10}
                autoComplete="new-password"
                placeholder="At least 10 characters"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              <span className="field-hint small muted">
                Use at least 10 characters. Avoid common passwords or your email address. Passwords are stored only as
                salted scrypt hashes and are never logged or returned.
              </span>
            </label>
            <label className="field">
              <span>Confirm password</span>
              <input
                type="password"
                required
                minLength={10}
                autoComplete="new-password"
                placeholder="Repeat your password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? "Creating account…" : "Create secure account"}
            </button>
            <p className="small muted auth-terms">
              By creating an account you agree to use the service responsibly. Email verification and password reset
              emails are available only when this deployment has email delivery configured; the app tells you honestly
              when it does not.
            </p>
          </form>

          <OAuthButtons
            providers={providers}
            oauthLoginUrl={oauthLoginUrl}
            nextPath="/app"
            showWhenUnconfigured={false}
          />

          {showcaseModeEnabled ? (
            <div className="showcase-login">
              <div className="divider">
                <span>Just exploring?</span>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-block"
                onClick={() => void handleShowcase()}
                disabled={showcaseSubmitting}
              >
                {showcaseSubmitting ? "Opening showcase…" : "Explore read-only showcase without an account"}
              </button>
            </div>
          ) : null}

          <p className="small muted auth-switch">
            Already have an account? <Link to="/login">Sign in</Link>
          </p>
        </>
      )}
    </AuthShell>
  );
}
