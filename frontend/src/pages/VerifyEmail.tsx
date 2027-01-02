import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { errorCode, errorMessage } from "../api";
import { useAuth } from "../auth";
import { AuthShell } from "../components/AuthShell";
import { Alert, LoadingState } from "../components/ui";

type VerifyState =
  | { phase: "idle" }
  | { phase: "verifying" }
  | { phase: "verified"; message: string }
  | { phase: "error"; code: string; message: string };

export default function VerifyEmailPage() {
  const { verifyEmail, refresh, authenticated, readOnly } = useAuth();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [state, setState] = useState<VerifyState>(() =>
    token ? { phase: "verifying" } : { phase: "idle" },
  );
  const startedRef = useRef(false);

  useEffect(() => {
    if (!token || startedRef.current) return;
    startedRef.current = true;
    let cancelled = false;
    async function run() {
      try {
        const result = await verifyEmail(token);
        if (cancelled) return;
        setState({ phase: "verified", message: result.message });
        // Refresh the session so an authenticated user's verified flag updates.
        void refresh();
      } catch (err) {
        if (cancelled) return;
        setState({ phase: "error", code: errorCode(err), message: errorMessage(err) });
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [token, verifyEmail, refresh]);

  return (
    <AuthShell
      eyebrow="Email verification"
      title="Verify email"
      subtitle="Verification links are single-use and expire automatically. Verifying confirms ownership of the email address on your account."
    >
      {!token ? (
        <Alert tone="warning" title="Verification link is incomplete">
          This page needs the verification token from your email link. Sign in and request a new verification email
          from Settings if needed.
        </Alert>
      ) : null}

      {state.phase === "verifying" ? <LoadingState label="Verifying your email address…" /> : null}

      {state.phase === "verified" ? (
        <Alert tone="success" title="Email verified">
          {state.message}
        </Alert>
      ) : null}

      {state.phase === "error" ? (
        <Alert tone="danger" title="Could not verify email">
          {state.message} You can request a new verification link from Settings after signing in.
        </Alert>
      ) : null}

      {state.phase !== "verifying" ? (
        <div className="inline-actions">
          {authenticated && !readOnly ? (
            <Link to="/app/settings" className="btn btn-primary">
              Open account settings
            </Link>
          ) : (
            <Link to="/login" className="btn btn-primary">
              Go to sign in
            </Link>
          )}
          <Link to="/" className="btn btn-secondary">
            Back to overview
          </Link>
        </div>
      ) : null}
    </AuthShell>
  );
}
