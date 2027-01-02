import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { errorMessage } from "../api";
import { useAuth } from "../auth";
import { AuthShell } from "../components/AuthShell";
import { Alert } from "../components/ui";

export default function ResetPasswordPage() {
  const { resetPassword } = useAuth();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ message: string; revokedSessions?: number } | null>(null);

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
      const response = await resetPassword(token, password);
      setResult({ message: response.message, revokedSessions: response.revoked_sessions });
      setPassword("");
      setConfirm("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthShell
      eyebrow="Account recovery"
      title="Choose a new password"
      subtitle="Password reset links are single-use and expire. Completing a reset revokes every active session for the account."
    >
      {!token ? (
        <Alert tone="warning" title="Reset link is incomplete">
          This page needs the reset token from your email link. Request a new link from the{" "}
          <Link to="/forgot-password">forgot password page</Link>.
        </Alert>
      ) : null}

      {error ? (
        <Alert tone="danger" title="Could not reset password">
          {error}
        </Alert>
      ) : null}

      {result ? (
        <>
          <Alert tone="success" title="Password reset complete">
            {result.message}
            {typeof result.revokedSessions === "number" ? (
              <p className="small">
                {result.revokedSessions} active session{result.revokedSessions === 1 ? "" : "s"} revoked.
              </p>
            ) : null}
          </Alert>
          <Link to="/login?reset=1" className="btn btn-primary btn-block">
            Sign in with your new password
          </Link>
        </>
      ) : (
        <>
          <form onSubmit={handleSubmit} className="form-stack" aria-label="Set a new password">
            <label className="field">
              <span>New password</span>
              <input
                type="password"
                required
                minLength={10}
                autoComplete="new-password"
                placeholder="At least 10 characters"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={!token}
              />
              <span className="field-hint small muted">
                Use at least 10 characters. Avoid common passwords or your email address.
              </span>
            </label>
            <label className="field">
              <span>Confirm new password</span>
              <input
                type="password"
                required
                minLength={10}
                autoComplete="new-password"
                placeholder="Repeat your new password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
                disabled={!token}
              />
            </label>
            <button type="submit" className="btn btn-primary btn-block" disabled={!token || submitting}>
              {submitting ? "Resetting password…" : "Reset password"}
            </button>
          </form>
          <p className="small muted auth-switch">
            <Link to="/forgot-password">Request a new reset link</Link> · <Link to="/login">Back to sign in</Link>
          </p>
        </>
      )}
    </AuthShell>
  );
}
