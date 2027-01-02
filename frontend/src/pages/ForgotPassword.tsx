import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { errorCode, errorMessage } from "../api";
import { useAuth } from "../auth";
import { AuthShell } from "../components/AuthShell";
import { Alert } from "../components/ui";

export default function ForgotPasswordPage() {
  const { emailDelivery, forgotPassword } = useAuth();
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSent(null);
    setSubmitting(true);
    try {
      const result = await forgotPassword(email.trim());
      setSent(
        result.message ??
          "If an account exists for that email, a password reset link has been sent.",
      );
    } catch (err) {
      setError({ code: errorCode(err), message: errorMessage(err) });
    } finally {
      setSubmitting(false);
    }
  }

  const deliveryConfigured = emailDelivery.configured;

  return (
    <AuthShell
      eyebrow="Account recovery"
      title="Reset your password"
      subtitle="Request a single-use password reset link. The link expires automatically and resets revoke every existing session."
    >
      {!deliveryConfigured ? (
        <Alert tone="warning" title="Email delivery not configured">
          <p>
            This deployment has no email delivery service configured (<code>RESEND_API_KEY</code> +{" "}
            <code>EMAIL_FROM</code>, or <code>SMTP_HOST</code>). Password reset emails cannot be sent, and this page
            will never claim one was sent.
          </p>
          <p>
            No email was sent. If you still have access to your account, sign in normally; otherwise ask the deployment
            owner to configure email delivery.
          </p>
        </Alert>
      ) : null}

      {error ? (
        <Alert tone="danger" title={error.code === "email_not_configured" ? "Email not configured" : "Could not request reset"}>
          {error.message}
        </Alert>
      ) : null}

      {sent ? (
        <Alert tone="success" title="Check your email">
          {sent}
        </Alert>
      ) : null}

      <form onSubmit={handleSubmit} className="form-stack" aria-label="Request password reset">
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
        <button
          type="submit"
          className="btn btn-primary btn-block"
          disabled={submitting || !deliveryConfigured}
        >
          {submitting
            ? "Requesting reset link…"
            : deliveryConfigured
              ? "Send password reset link"
              : "Email delivery not configured"}
        </button>
      </form>

      <p className="small muted auth-switch">
        Remembered your password? <Link to="/login">Back to sign in</Link>
      </p>
    </AuthShell>
  );
}
