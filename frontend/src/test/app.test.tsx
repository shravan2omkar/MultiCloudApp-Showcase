import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { AuthProvider } from "../auth";

const USER = {
  id: "user-1",
  email: "owner@example.com",
  name: "Cloud Owner",
  avatar_url: null,
  is_admin: false,
  created_at: "2026-01-01T00:00:00Z",
  last_login_at: "2026-01-02T00:00:00Z",
};

const AUTH_ME = {
  authenticated: true,
  user: USER,
  csrf_token: "csrf-token",
  providers: { google: false, github: false, dev: true },
  demo_mode_enabled: true,
};

const ANON_ME = {
  authenticated: false,
  user: null,
  csrf_token: null,
  providers: { google: false, github: false, dev: true },
  demo_mode_enabled: true,
};

const CATALOG = {
  version: "2026-12-26.1",
  last_reviewed: "2026-12-26",
  providers: {
    aws: {
      display_name: "Amazon Web Services",
      regions: [{ id: "us-east-1", display_name: "US East (N. Virginia)" }],
      machine_types: {
        "t3.micro": { display_name: "t3.micro", vcpus: 2, memory_mb: 1024, architecture: "x86_64" },
      },
      disk_types: ["gp3", "gp2", "standard"],
      max_disk_gb: 30,
      max_instances: 1,
      verification: "Operator confirms AWS Free Tier eligibility.",
      warnings: ["Data transfer out is not covered."],
    },
    gcp: {
      display_name: "Google Cloud",
      regions: [{ id: "us-west1", display_name: "US West (Oregon)" }],
      machine_types: {
        "e2-micro": { display_name: "e2-micro", vcpus: 2, memory_mb: 1024, architecture: "x86_64" },
      },
      disk_types: ["pd-standard"],
      max_disk_gb: 30,
      max_instances: 1,
      allowed_image_projects: ["debian-cloud", "ubuntu-os-cloud"],
      verification: "Billing account check.",
      warnings: [],
    },
    oci: {
      display_name: "Oracle Cloud Infrastructure",
      regions: "Provider home region (tenancy subscription).",
      region_source: "tenancy subscriptions",
      machine_types: {
        "VM.Standard.E2.1.Micro": {
          display_name: "VM.Standard.E2.1.Micro",
          vcpus: 1,
          memory_mb: 1024,
          architecture: "x86_64",
        },
      },
      disk_types: ["boot"],
      min_boot_gb: 50,
      max_storage_gb: 200,
      max_instances: 2,
      verification: "Always Free tenancy check.",
      warnings: ["Public IP blocked."],
    },
  },
};

const META = {
  app_version: "2.0.0",
  catalog: CATALOG,
  demo_mode_enabled: true,
  policy: {
    catalog_version: "2026-12-26.1",
    requires_confirmation: true,
    auto_upgrade_blocked: true,
    unknown_configuration_policy: "blocked",
  },
};

const AWS_CREDENTIAL = {
  provider: "aws",
  label: "Personal AWS",
  status: "validated",
  message: "STS identity verified.",
  last_validated_at: "2026-01-02T00:00:00Z",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-02T00:00:00Z",
  metadata: { account_id: "123456789012" },
};

const DEMO_INSTANCE = {
  id: "demo-1",
  external_id: "demo-aws-1",
  provider: "aws",
  name: "demo-web",
  state: "RUNNING",
  region: "us-east-1",
  zone: "us-east-1a",
  machine_type: "t3.micro",
  architecture: "x86_64",
  private_ip: "10.0.0.10",
  public_ip: null,
  disk_type: "gp3",
  disk_gb: 8,
  is_demo: true,
  demo_label: "DEMO DATA - not a real cloud resource",
  provider_metadata: { note: "simulated" },
  last_synced_at: "2026-01-02T00:00:00Z",
};

const DASHBOARD = {
  connected_providers: [AWS_CREDENTIAL],
  instances: {
    real_total: 0,
    demo_total: 1,
    by_provider: {},
    by_state: {},
  },
  recent_operations: [],
  recent_audit_logs: [],
  catalog_version: "2026-12-26.1",
  demo_mode_enabled: true,
};

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

interface RecordedCall {
  url: string;
  method: string;
  body: unknown;
  headers: Headers;
}

type Handler = (call: RecordedCall) => unknown | { status: number; body: unknown } | undefined;

function installFetch(handler: Handler): RecordedCall[] {
  const calls: RecordedCall[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      let body: unknown = null;
      if (typeof init?.body === "string" && init.body) {
        try {
          body = JSON.parse(init.body);
        } catch {
          body = init.body;
        }
      }
      const call: RecordedCall = {
        url,
        method,
        body,
        headers: new Headers(init?.headers),
      };
      calls.push(call);
      const result = handler(call);
      if (result === undefined) {
        return jsonResponse({ error: { code: "not_found", message: `Unhandled ${method} ${url}` } }, 404);
      }
      if (result && typeof result === "object" && "status" in result && "body" in result) {
        const wrapped = result as { status: number; body: unknown };
        return jsonResponse(wrapped.body, wrapped.status);
      }
      return jsonResponse(result);
    }),
  );
  return calls;
}

function renderApp(initialPath = "/") {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Landing page", () => {
  it("renders the headline, providers and calls to action", async () => {
    installFetch((call) => {
      if (call.url === "/api/auth/me") return ANON_ME;
      return undefined;
    });
    renderApp("/");
    expect(
      await screen.findByRole("heading", { level: 1, name: /explicit free-tier guardrails/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/no silent paid fallbacks/i)).toBeDefined();
    expect(screen.getAllByText(/Amazon Web Services/i).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Sign in/i }).length).toBeGreaterThan(0);
  });
});

describe("Authentication flow", () => {
  it("redirects unauthenticated /app visits to login and shows only configured sign-in methods", async () => {
    installFetch((call) => {
      if (call.url === "/api/auth/me") return ANON_ME;
      return undefined;
    });
    renderApp("/app");
    expect(await screen.findByRole("heading", { name: /^Sign in$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Google sign-in not configured/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /GitHub sign-in not configured/i })).toBeDisabled();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
  });

  it("signs in through the development login and loads the dashboard", async () => {
    let signedIn = false;
    const calls = installFetch((call) => {
      if (call.url === "/api/auth/me") return signedIn ? AUTH_ME : ANON_ME;
      if (call.url === "/api/auth/dev-login" && call.method === "POST") {
        signedIn = true;
        return { authenticated: true, user: USER, csrf_token: "csrf-from-login" };
      }
      if (call.url === "/api/dashboard") return DASHBOARD;
      return undefined;
    });
    const user = userEvent.setup();
    renderApp("/app");
    await screen.findByRole("heading", { name: /^Sign in$/i });

    await user.type(screen.getByLabelText("Email"), "owner@example.com");
    await user.click(screen.getByRole("button", { name: /Sign in locally/i }));

    expect(await screen.findByRole("heading", { name: /^Dashboard$/i })).toBeInTheDocument();
    const loginCall = calls.find((call) => call.url === "/api/auth/dev-login");
    expect(loginCall?.body).toEqual({ email: "owner@example.com", name: "owner" });
    expect(await screen.findByText("Personal AWS")).toBeInTheDocument();
  });
});

describe("Dashboard page", () => {
  it("shows provider, inventory summary, demo controls and seeds demo data with CSRF protection", async () => {
    const calls = installFetch((call) => {
      if (call.url === "/api/auth/me") return AUTH_ME;
      if (call.url === "/api/dashboard") return DASHBOARD;
      if (call.url === "/api/instances/demo" && call.method === "POST") {
        return { instances: [DEMO_INSTANCE], notice: "Seeded demo records." };
      }
      return undefined;
    });
    const user = userEvent.setup();
    renderApp("/app");

    expect(await screen.findByRole("heading", { name: /^Dashboard$/i })).toBeInTheDocument();
    expect(await screen.findByText("Personal AWS")).toBeInTheDocument();
    expect(screen.getByText("Cached real instances")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Clear demo records/i })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: /Seed demo instances/i }));
    await waitFor(() => {
      const seedCall = calls.find((call) => call.url === "/api/instances/demo" && call.method === "POST");
      expect(seedCall).toBeDefined();
      expect(seedCall?.headers.get("X-CSRF-Token")).toBe("csrf-token");
    });
    expect(await screen.findByText(/Seeded demo records/i)).toBeInTheDocument();
  });
});

describe("Free-tier policy page", () => {
  it("renders the catalog and avoids guaranteeing zero cost", async () => {
    installFetch((call) => {
      if (call.url === "/api/auth/me") return AUTH_ME;
      if (call.url === "/api/meta") return META;
      return undefined;
    });
    renderApp("/app/policy");
    expect(await screen.findByRole("heading", { name: /Free-tier policy/i })).toBeInTheDocument();
    expect(await screen.findByText("2026-12-26.1", { selector: ".mono" })).toBeInTheDocument();
    expect(screen.getByText(/can still be billed directly by the provider/i)).toBeInTheDocument();
    expect(screen.getAllByText(/t3\.micro/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Data transfer out is not covered/i)).toBeInTheDocument();
  });
});

describe("Create instance wizard", () => {
  it("walks through all 10 steps, enforces eligibility, policy check and explicit confirmation", async () => {
    const calls = installFetch((call) => {
      if (call.url === "/api/auth/me") return AUTH_ME;
      if (call.url === "/api/meta") return META;
      if (call.url === "/api/credentials") return { credentials: [AWS_CREDENTIAL] };
      if (call.url === "/api/providers/aws/eligibility") {
        return { eligibility: { status: "verified", message: "AWS account eligible.", source: "operator", details: {} } };
      }
      if (call.url === "/api/providers/aws/regions") {
        return {
          regions: [
            {
              id: "us-east-1",
              display_name: "US East (N. Virginia)",
              free_tier_eligible: true,
              zones: ["us-east-1a", "us-east-1b"],
              note: "Free-tier allowlisted",
            },
          ],
        };
      }
      if (call.url.startsWith("/api/providers/aws/machine-types")) {
        return {
          machine_types: [
            {
              id: "t3.micro",
              display_name: "t3.micro",
              vcpus: 2,
              memory_mb: 1024,
              architecture: "x86_64",
              free_tier_eligible: true,
            },
          ],
        };
      }
      if (call.url.startsWith("/api/providers/aws/images")) {
        return {
          images: [
            {
              id: "ami-12345678",
              name: "Amazon Linux 2023",
              project: "amazon",
              architecture: "x86_64",
              family: "al2023-ami",
            },
          ],
        };
      }
      if (call.url === "/api/instances/plan" && call.method === "POST") {
        return {
          allowed: true,
          status: "eligible",
          decision: {
            provider: "aws",
            allowed: true,
            status: "eligible",
            catalog_version: "2026-12-26.1",
            checks: [
              {
                code: "machine_type_allowed",
                status: "eligible",
                message: "t3.micro is allowlisted.",
                blocking: false,
              },
            ],
            warnings: ["Data transfer out is not covered."],
            normalized_spec: { region: "us-east-1", machine_type: "t3.micro", disk_gb: 8 },
            requires_confirmation: true,
          },
          catalog_version: "2026-12-26.1",
          confirmation_token: "confirm-token-1",
          plan_id: "plan-1",
          expires_at: "2026-12-26T12:00:00Z",
          requires_confirmation: true,
        };
      }
      if (call.url === "/api/instances/confirm" && call.method === "POST") {
        return {
          status: 201,
          body: {
            operation: {
              id: "op-1",
              provider: "aws",
              credential_id: "cred-1",
              instance_external_id: "i-abc123",
              action: "create",
              status: "accepted",
              provider_request_id: "req-1",
              error_code: null,
              message: "Provider accepted the create request.",
              idempotency_key: "idem-1",
              request_spec: {},
              result: {},
              created_at: "2026-01-02T00:00:00Z",
              completed_at: null,
            },
            instance: {
              id: "inst-1",
              external_id: "i-abc123",
              provider: "aws",
              name: "vm-test01",
              state: "PENDING",
              region: "us-east-1",
              zone: "us-east-1a",
              machine_type: "t3.micro",
              architecture: "x86_64",
              private_ip: null,
              public_ip: null,
              disk_type: "gp3",
              disk_gb: 8,
              is_demo: false,
              demo_label: null,
              provider_metadata: {},
              last_synced_at: null,
            },
            replayed: false,
          },
        };
      }
      return undefined;
    });

    const user = userEvent.setup();
    renderApp("/app/create");

    expect(await screen.findByRole("heading", { name: /Step 1 of 10: Provider/i })).toBeInTheDocument();

    // Step 1: provider selection requires a connected credential.
    await user.click(await screen.findByRole("button", { name: /Credential connected/i }));
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 2: eligibility is verified server-side before continuing.
    expect(await screen.findByText("AWS account eligible.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /Continue/i })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 3: instance name has a valid generated default.
    expect(screen.getByRole("heading", { name: /Step 3 of 10: Instance name/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 4: only the eligible region is listed and auto-selected.
    expect(screen.getByRole("heading", { name: /Step 4 of 10: Region/i })).toBeInTheDocument();
    expect(await screen.findByText("US East (N. Virginia)")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /Continue/i })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 5: zone is optional.
    expect(screen.getByRole("heading", { name: /Step 5 of 10: Zone \/ AD/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 6: machine type from verified catalog.
    expect(screen.getByRole("heading", { name: /Step 6 of 10: Machine type/i })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /t3\.micro/i }));
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 7: image select.
    expect(screen.getByRole("heading", { name: /Step 7 of 10: Image/i })).toBeInTheDocument();
    const imageSelect = await screen.findByLabelText("Image");
    await waitFor(() => expect(within(imageSelect).getAllByRole("option").length).toBeGreaterThan(1));
    await user.selectOptions(imageSelect, "ami-12345678");
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 8: storage defaults within limits.
    expect(screen.getByRole("heading", { name: /Step 8 of 10: Storage/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 9: networking / public IP is off by default.
    expect(screen.getByRole("heading", { name: /Step 9 of 10: Networking/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/Request a public IP address/i)).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: /Continue/i }));

    // Step 10: review, run policy check, explicit confirmation.
    expect(screen.getByRole("heading", { name: /Step 10 of 10: Review & confirm/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Run free-tier policy check/i }));

    expect(await screen.findByText(/Policy check passed/i, { selector: ".alert-title" })).toBeInTheDocument();
    expect(screen.getByText(/Data transfer out is not covered/i)).toBeInTheDocument();
    const confirmButton = screen.getByRole("button", { name: /Confirm & provision AWS instance/i });
    expect(confirmButton).toBeDisabled();

    const planCall = calls.find((call) => call.url === "/api/instances/plan");
    expect(planCall?.body).toMatchObject({
      provider: "aws",
      spec: {
        region: "us-east-1",
        machine_type: "t3.micro",
        image_id: "ami-12345678",
        disk_type: "gp3",
        disk_gb: 8,
        assign_public_ip: false,
      },
    });

    await user.click(screen.getByLabelText(/I have reviewed this configuration/i));
    expect(confirmButton).toBeEnabled();
    await user.click(confirmButton);

    const confirmCall = await waitFor(() => {
      const found = calls.find((call) => call.url === "/api/instances/confirm");
      expect(found).toBeDefined();
      return found!;
    });
    expect(confirmCall.body).toMatchObject({ confirmation_token: "confirm-token-1" });
    expect(confirmCall.headers.get("X-CSRF-Token")).toBe("csrf-token");
    expect(await screen.findByText(/Provisioning request accepted/i)).toBeInTheDocument();
  }, 20000);
});
