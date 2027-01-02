import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { LoadingState } from "./ui";

const NAV_ITEMS = [
  { to: "/app", label: "Dashboard", end: true },
  { to: "/app/executive", label: "Executive Command Center" },
  { to: "/app/providers", label: "Providers" },
  { to: "/app/instances", label: "Instances" },
  { to: "/app/create", label: "Create instance" },
  { to: "/app/policy", label: "Free-tier policy" },
  { to: "/app/agent", label: "MultiCloudApp Intelligence" },
  { to: "/app/monitoring", label: "Monitoring" },
  { to: "/app/audit", label: "Audit logs" },
  { to: "/app/help", label: "Help & docs" },
  { to: "/app/settings", label: "Settings" },
  { to: "/app/demo", label: "Demo & Architecture" },
  { to: "/app/ai-roadmap", label: "AI Intelligence Roadmap" },
];

export function ProtectedRoute() {
  const { loading, authenticated } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="page-center">
        <LoadingState label="Checking your session…" />
      </div>
    );
  }
  if (!authenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  return <Outlet />;
}

export function AppLayout() {
  const { user, logout, readOnly } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [menuOpen]);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>
      <div className="app-shell">
        {menuOpen ? (
          <button
            type="button"
            className="sidebar-scrim"
            aria-label="Close navigation"
            onClick={() => setMenuOpen(false)}
          />
        ) : null}
        <aside className={`sidebar ${menuOpen ? "sidebar-open" : ""}`} aria-label="Sidebar">
          <div className="brand">
            <img src="/favicon.svg" alt="" width={32} height={32} />
            <div>
              <span className="brand-name">MultiCloud</span>
              <span className="brand-sub">Control Center</span>
            </div>
          </div>
          <nav className="nav" id="primary-navigation" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `nav-link ${isActive ? "nav-link-active" : ""}`}
                onClick={() => setMenuOpen(false)}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="sidebar-foot">
            {readOnly ? (
              <p className="small muted">
                Read-only showcase. Cloud provider connections, credential storage and provisioning are disabled.
              </p>
            ) : (
              <p className="small muted">
                Free-tier-first. Auto-upgrades and paid fallbacks are always blocked by the server-side policy engine.
              </p>
            )}
          </div>
        </aside>

        <div className="main-area">
          {readOnly ? (
            <div className="showcase-banner" role="status">
              <strong>SHOWCASE · READ-ONLY DEMO</strong>
              <span>
                Shared demo workspace. DEMO records are simulated; no real cloud account is connected and every change
                is disabled.
              </span>
            </div>
          ) : null}
          <header className="topbar">
            <button
              type="button"
              className="btn btn-ghost menu-toggle"
              aria-label="Toggle navigation"
              aria-expanded={menuOpen}
              aria-controls="primary-navigation"
              onClick={() => setMenuOpen((open) => !open)}
            >
              ☰ Menu
            </button>
            <div className="topbar-right">
              {user ? (
                <>
                  <span className="user-chip" title={user.email}>
                    <span className="avatar" aria-hidden="true">
                      {(user.name || user.email || "?").slice(0, 1).toUpperCase()}
                    </span>
                    <span className="user-meta">
                      <span className="user-name">{user.name || "Signed in"}</span>
                      <span className="user-email">{user.email}</span>
                    </span>
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={handleLogout}
                    disabled={loggingOut}
                  >
                    {loggingOut ? "Signing out…" : readOnly ? "Exit showcase" : "Sign out"}
                  </button>
                </>
              ) : null}
            </div>
          </header>
          <main className="content" id="main-content" tabIndex={-1}>
            <Outlet />
          </main>
          <footer className="app-footer">
            <span>MultiCloud Control Center</span>
            <span>No automatic paid upgrades · Explicit confirmation required</span>
            <Link to="/app/help">Docs &amp; troubleshooting</Link>
          </footer>
        </div>
      </div>
    </>
  );
}
