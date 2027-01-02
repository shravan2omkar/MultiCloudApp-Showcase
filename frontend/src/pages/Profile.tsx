import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, Card, KeyValue, PageHeader } from "../components/ui";
import { formatDate } from "../format";
import type { User } from "../types";

export default function ProfilePage() {
  const { user, setUser, demoModeEnabled, readOnly } = useAuth();
  const [name, setName] = useState(user?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const result = await apiFetch<{ user: User }>("/api/auth/profile", {
        method: "PATCH",
        json: { name: name.trim() },
      });
      setUser(result.user);
      setName(result.user.name);
      setMessage({ tone: "success", text: "Profile updated." });
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  if (!user) return null;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Account"
        title="Profile &amp; settings"
        description="Your account details, session security and deployment behaviour visible to this tenant."
      />

      {message ? <Alert tone={message.tone}>{message.text}</Alert> : null}
      {readOnly ? (
        <Alert tone="info" title="Read-only showcase">
          Account details are fixed for the shared showcase workspace. Sign in with your own OAuth account to manage
          profile settings.
        </Alert>
      ) : null}

      <div className="grid grid-2">
        <Card title="Profile" subtitle="Your display name is shown in the app and audit logs alongside your account.">
          <dl className="kv-grid">
            <KeyValue label="Email">{user.email}</KeyValue>
            <KeyValue label="Account ID">
              <span className="mono small break-word">{user.id}</span>
            </KeyValue>
            <KeyValue label="Role">{user.is_admin ? "Administrator" : "Member"}</KeyValue>
            <KeyValue label="Joined">{formatDate(user.created_at)}</KeyValue>
            <KeyValue label="Last sign-in">{formatDate(user.last_login_at)}</KeyValue>
          </dl>
          <form className="form-stack" onSubmit={handleSave}>
            <label className="field">
              <span>Display name</span>
              <input
                type="text"
                maxLength={200}
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
                autoComplete="name"
                disabled={readOnly}
              />
            </label>
            <div>
              <button type="submit" className="btn btn-primary" disabled={readOnly || busy || name.trim().length === 0}>
                {busy ? "Saving…" : "Save profile"}
              </button>
            </div>
          </form>
        </Card>

        <Card title="Session & security" subtitle="How your session and stored credentials are protected.">
          <ul className="list-tight">
            <li>Session cookies are HTTP-only, signed by the server and invalidated on sign-out.</li>
            <li>Every state-changing request requires a CSRF token tied to your session.</li>
            <li>Cloud credentials are encrypted with AES-256-GCM using a server-held master key and never returned by the API.</li>
            <li>All tenant data (credentials, cached inventory, plans, operations, audit logs) is isolated to your user ID.</li>
            <li>Signing out revokes the current session on the server, not only in the browser.</li>
          </ul>
          <div className="inline-actions">
            <Link to="/app/audit" className="btn btn-secondary btn-small">
              View audit log
            </Link>
            <Link to="/app/policy" className="btn btn-ghost btn-small">
              Free-tier policy
            </Link>
          </div>
        </Card>
      </div>

      <Card title="Server configuration visible to you" subtitle="Read-only deployment capabilities exposed by the API.">
        <dl className="kv-grid">
          <KeyValue label="Demo mode">{demoModeEnabled ? "Enabled — labelled demo records available" : "Disabled"}</KeyValue>
          <KeyValue label="OAuth login">Google / GitHub when configured by the operator</KeyValue>
          <KeyValue label="Policy engine">Server-side, fail-closed, explicit confirmation required</KeyValue>
          <KeyValue label="Automatic paid upgrades">Never</KeyValue>
        </dl>
        <p className="small muted">
          Secrets such as master keys, OAuth client secrets and database URLs are held only in the server environment and
          are never exposed to the browser.
        </p>
      </Card>
    </div>
  );
}
