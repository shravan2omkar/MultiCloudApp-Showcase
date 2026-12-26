import { Link } from "react-router-dom";

import { Alert, Card, PageHeader } from "../components/ui";

const SETUP_GUIDES = [
  {
    provider: "AWS",
    doc: "docs/AWS_SETUP.md",
    steps: [
      "Create a dedicated IAM user or role — never use root access keys.",
      "Attach only the EC2 and STS permissions listed in the setup guide (describe, run, start, stop, reboot, terminate).",
      "Create an access key for that user and paste the key ID and secret into Providers.",
      "Validate the credential; the app checks it with STS GetCallerIdentity and EC2 DescribeRegions.",
    ],
  },
  {
    provider: "Google Cloud",
    doc: "docs/GCP_SETUP.md",
    steps: [
      "Create a dedicated service account in the Google Cloud project.",
      "Grant Compute Engine permissions plus Cloud Billing read access so eligibility can be verified.",
      "Create a JSON key for the service account and paste the full JSON into Providers.",
      "Validate; the app checks the key against Compute Engine and billing metadata.",
    ],
  },
  {
    provider: "Oracle Cloud",
    doc: "docs/OCI_SETUP.md",
    steps: [
      "Create a dedicated IAM user with a least-privilege policy for compute instances and volumes.",
      "Generate an API signing key pair and add the public key to the user.",
      "Paste the tenancy OCID, user OCID, key fingerprint, private key and home region into Providers.",
      "Validate; the app lists the tenancy subscriptions to confirm the home region.",
    ],
  },
];

const FAQ = [
  {
    q: "Is anything created when I run the policy check?",
    a: "No. The policy check only evaluates the requested configuration against the server-side allowlist and stores a short-lived plan. Provisioning happens only after you tick the explicit confirmation box and confirm, and the policy is re-evaluated at that moment.",
  },
  {
    q: "Does “eligible” mean the instance is guaranteed to be free?",
    a: "No. Eligible means the configuration matches the verified free-tier allowlist. Providers can still charge for usage outside free allowances (egress, extra storage, public IPs, account terms not eligible for free tier). The app never claims 100% free and never auto-upgrades or falls back to paid options.",
  },
  {
    q: "Why was my public IP request blocked?",
    a: "Public IPv4/external IP addresses are commonly chargeable outside limited free allowances. The policy engine flags them as potentially chargeable and blocks provisioning. Remove the public IP request and retry.",
  },
  {
    q: "Why does my account say “requires verification”?",
    a: "AWS and Google Cloud free-tier eligibility depends on account age, usage and billing history that the app cannot always confirm with least-privilege credentials. Until the operator or provider confirms eligibility, provisioning is blocked by default.",
  },
  {
    q: "What is demo mode?",
    a: "Demo records are clearly labelled DEMO DATA and stored only in your account. They let you explore the dashboard and audit log without cloud credentials. Actions on demo records never call a provider API and never create, change or delete real resources.",
  },
  {
    q: "Are my cloud credentials safe?",
    a: "Credentials are sent over HTTPS, validated directly with the provider, encrypted with AES-256-GCM using a server-held master key, and never returned by the API, shown in the UI, or written to audit logs. Disconnecting a provider deletes the stored ciphertext.",
  },
  {
    q: "What happens if the provider is out of capacity?",
    a: "The request fails with the provider's error. The app never retries with a paid shape or a different region automatically. You can choose another allowlisted region yourself and run the policy check again.",
  },
  {
    q: "Can I deploy this on Render?",
    a: "Yes. The repository includes a single-origin root Dockerfile and render.yaml blueprint using Render's free web service plus an external PostgreSQL/Supabase database. See docs/RENDER_DEPLOYMENT.md for required environment variables. The blueprint never provisions cloud VMs or paid infrastructure.",
  },
];

export default function HelpPage() {
  return (
    <div className="page">
      <PageHeader
        eyebrow="Documentation"
        title="Help &amp; docs"
        description="Setup guides, how the free-tier protection works, and answers to common questions."
      />

      <Alert tone="info" title="Documentation lives in the repository">
        Full guides are in the <code>docs/</code> folder: <code>USER_GUIDE.md</code>, <code>FREE_TIER_POLICY.md</code>,{" "}
        <code>SECURITY.md</code>, <code>ARCHITECTURE.md</code>, <code>RENDER_DEPLOYMENT.md</code>,{" "}
        <code>TROUBLESHOOTING.md</code>, and per-provider setup guides. The overview below summarises the key flows.
      </Alert>

      <Card title="Quick workflow" subtitle="From zero to a policy-checked instance.">
        <ol className="steps-list">
          <li>
            <strong>Sign in</strong> with Google, GitHub (when configured) or development login on a local deployment.
          </li>
          <li>
            <strong>Connect a provider</strong> on the <Link to="/app/providers">Providers</Link> page using a
            least-privilege credential. The app validates it with the provider before storing it encrypted.
          </li>
          <li>
            <strong>Create an instance</strong> with the 10-step wizard on the{" "}
            <Link to="/app/create">Create instance</Link> page. Choose only options from the verified catalog.
          </li>
          <li>
            <strong>Run the policy check</strong> on the review step, read every check and warning, then tick the
            confirmation checkbox and confirm. The instance is provisioned with your connected credentials.
          </li>
          <li>
            <strong>Manage it</strong> from <Link to="/app/instances">Instances</Link>: start, stop, reboot, or terminate
            with explicit confirmation. Power actions outside the verified catalog are blocked.
          </li>
        </ol>
      </Card>

      <div className="grid grid-3">
        {SETUP_GUIDES.map((guide) => (
          <Card key={guide.provider} title={`${guide.provider} setup`} subtitle={`See ${guide.doc}`}>
            <ol className="steps-list small">
              {guide.steps.map((step, index) => (
                <li key={index}>{step}</li>
              ))}
            </ol>
            <Link to="/app/providers" className="btn btn-secondary btn-small">
              Open Providers
            </Link>
          </Card>
        ))}
      </div>

      <Card title="Frequently asked questions">
        <div className="faq-list">
          {FAQ.map((item) => (
            <details key={item.q} className="faq-item">
              <summary>{item.q}</summary>
              <p>{item.a}</p>
            </details>
          ))}
        </div>
      </Card>

      <Card title="Still stuck?">
        <ul className="list-tight">
          <li>
            <code>docs/TROUBLESHOOTING.md</code> — common errors for OAuth, database, provider validation and policy
            blocks.
          </li>
          <li>
            <code>docs/RENDER_DEPLOYMENT.md</code> — environment variables and deployment steps.
          </li>
          <li>
            <code>docs/FREE_TIER_POLICY.md</code> — exact allowlists and limits enforced by the policy engine.
          </li>
          <li>
            <code>docs/SECURITY.md</code> — credential handling, sessions and tenant isolation model.
          </li>
        </ul>
      </Card>
    </div>
  );
}
