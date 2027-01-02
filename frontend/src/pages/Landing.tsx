import { Link } from "react-router-dom";

import { useAuth } from "../auth";

const PROVIDERS = [
  {
    id: "aws",
    name: "Amazon Web Services",
    note: "EC2 micro/small burstable instances, EBS gp3/gp2/standard up to 30 GB, one instance. Requires operator-verified account eligibility for credits-based Free plan.",
  },
  {
    id: "gcp",
    name: "Google Cloud",
    note: "One e2-micro in us-west1, us-central1 or us-east1 with up to 30 GB pd-standard and allowlisted public images.",
  },
  {
    id: "oci",
    name: "Oracle Cloud Infrastructure",
    note: "Always Free home-region shapes: AMD Micro or Ampere A1 Flex up to 2 OCPU / 12 GB, boot volumes from 50 GB, 200 GB total storage.",
  },
];

const STEPS = [
  {
    title: "Connect a least-privilege credential",
    body: "Cloud credentials are validated with the provider, encrypted with AES-256-GCM, and never returned or logged in plaintext.",
  },
  {
    title: "Review a 10-step creation wizard",
    body: "Choose region, machine type, image and disk from provider data. Unsafe or unknown options cannot be selected.",
  },
  {
    title: "Server-side policy check",
    body: "Every configuration is evaluated against a versioned, explicit free-tier allowlist. Unknown or unverifiable configurations fail closed.",
  },
  {
    title: "Explicit confirmation, then provision",
    body: "Nothing runs until you confirm the reviewed configuration. The policy is re-evaluated at confirmation time and each confirmation token works once.",
  },
];

export default function LandingPage() {
  const { authenticated, loading, showcaseModeEnabled } = useAuth();

  return (
    <div className="landing">
      <header className="landing-nav">
        <Link to="/" className="brand brand-link">
          <img src="/favicon.svg" alt="" width={34} height={34} />
          <div>
            <span className="brand-name">MultiCloud</span>
            <span className="brand-sub">Control Center</span>
          </div>
        </Link>
        <nav className="landing-nav-actions" aria-label="Public demonstration and account">
          <Link to="/app/demo" className="btn btn-ghost">
            Demo &amp; Architecture
          </Link>
          <Link to="/app/ai-roadmap" className="btn btn-ghost">
            AI Intelligence Roadmap
          </Link>
          {!loading && authenticated ? (
            <Link to="/app" className="btn btn-primary">
              Open dashboard
            </Link>
          ) : (
            <>
              <Link to="/login" className="btn btn-secondary">
                Sign in
              </Link>
              <Link to="/login" className="btn btn-primary">
                {showcaseModeEnabled ? "Open showcase" : "Get started"}
              </Link>
            </>
          )}
        </nav>
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <p className="eyebrow">Free-tier-first cloud control plane</p>
            <h1>
              Run VMs across AWS, Google Cloud and Oracle Cloud with <span className="text-gradient">explicit free-tier guardrails.</span>
            </h1>
            <p className="hero-lead">
              MultiCloud Control Center puts a strict, server-side policy engine between you and paid infrastructure.
              It never auto-upgrades to paid shapes, never silently falls back to a chargeable configuration, and only
              labels a configuration eligible when it is explicitly in the verified allowlist. Eligibility is not a
              zero-cost guarantee — provider overages and terms still apply.
            </p>
            <div className="hero-actions">
              <Link to={authenticated ? "/app" : "/login"} className="btn btn-primary btn-large">
                {authenticated
                  ? "Go to dashboard"
                  : showcaseModeEnabled
                    ? "Explore read-only showcase"
                    : "Sign in to connect a provider"}
              </Link>
              <Link to="/login" className="btn btn-ghost btn-large">
                {showcaseModeEnabled ? "About the public showcase" : "Explore with demo data"}
              </Link>
            </div>
            <ul className="hero-points">
              <li>Explicit allowlists only — unknown configurations are blocked by default</li>
              <li>AES-256-GCM encrypted credentials, decrypted only for provider calls you trigger</li>
              <li>Full audit trail of plans, confirmations, blocked actions and operations</li>
              <li>Live cloud calls are never simulated — demo records are clearly labelled</li>
            </ul>
          </div>
          <div className="hero-card" aria-hidden="true">
            <div className="hero-card-head">
              <span className="dot dot-ok" />
              <span>Policy evaluation</span>
              <span className="mono muted">2026-12-26.1</span>
            </div>
            <div className="hero-line">
              <span>provider</span>
              <span className="mono">aws · t3.micro</span>
            </div>
            <div className="hero-line">
              <span>disk</span>
              <span className="mono">gp3 · 8 GB / 30 GB max</span>
            </div>
            <div className="hero-line">
              <span>public IPv4</span>
              <span className="mono text-danger">blocked · potentially chargeable</span>
            </div>
            <div className="hero-line">
              <span>auto-upgrade</span>
              <span className="mono text-danger">disabled</span>
            </div>
            <div className="hero-verdict">
              <span className="badge badge-ok">Eligible — requires explicit confirmation</span>
            </div>
          </div>
        </section>

        <section className="landing-section">
          <div className="section-heading">
            <p className="eyebrow">Supported providers</p>
            <h2>Three clouds. One safety model.</h2>
            <p>
              Each provider adapter normalises inventory, discovery and lifecycle operations behind one interface, while
              the policy engine keeps the final say on what may be provisioned.
            </p>
          </div>
          <div className="grid grid-3">
            {PROVIDERS.map((provider) => (
              <article key={provider.id} className="feature-card">
                <span className={`provider-badge provider-${provider.id}`}>{provider.id.toUpperCase()}</span>
                <h3>{provider.name}</h3>
                <p>{provider.note}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-section">
          <div className="section-heading">
            <p className="eyebrow">Guardrails by design</p>
            <h2>How provisioning stays inside the free tier</h2>
          </div>
          <ol className="steps-grid">
            {STEPS.map((step, index) => (
              <li key={step.title} className="feature-card">
                <span className="step-number">{index + 1}</span>
                <h3>{step.title}</h3>
                <p>{step.body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="landing-section">
          <div className="callout">
            <div>
              <h2>
                {showcaseModeEnabled
                  ? "Explore the read-only public showcase with clearly labelled demo data."
                  : "Start with mock demo data if you are not ready to connect a cloud."}
              </h2>
              <p>
                {showcaseModeEnabled
                  ? "A shared, read-only showcase workspace is available without OAuth sign-in. Demo records are simulated and labelled DEMO; no cloud provider is contacted and no real resources are created or modified."
                  : "Demo mode creates clearly labelled placeholder instances inside your own account so you can explore the dashboard, inventory and audit log. No cloud provider is contacted, and no real resources are created."}
              </p>
            </div>
            <Link to="/login" className="btn btn-primary btn-large">
              {showcaseModeEnabled ? "Open read-only showcase" : "Sign in to get started"}
            </Link>
          </div>
        </section>
      </main>

      <footer className="landing-footer">
        <span>MultiCloud Control Center</span>
        <span>Free-tier-first · Explicit confirmation · No silent paid fallbacks</span>
      </footer>
    </div>
  );
}
