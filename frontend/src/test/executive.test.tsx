import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "../components/ErrorBoundary";
import ExecutivePage from "../pages/Executive";
import type { ExecutiveOverview } from "../types";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

function overview(overrides: Partial<ExecutiveOverview> = {}): ExecutiveOverview {
  return {
    generated_at: "2026-12-26T12:00:00Z",
    window: "7d",
    window_start: "2026-12-19T12:00:00Z",
    provider: "all",
    app_version: "2.0.0",
    catalog_version: "2026-12-26.1",
    release: "commit-abc",
    environment: "production",
    demo_mode_enabled: true,
    filters: { window: "7d", provider: "all", windows: ["24h", "7d", "30d", "all"], providers: ["all", "aws", "gcp", "oci"] },
    metric_contract: {
      live: "Measured from persisted application data.",
      demo: "Derived from clearly labelled demo records.",
      unavailable: "Requires an external integration that is not configured.",
      as_of: "Evaluation timestamp.",
    },
    sections: [
      {
        id: "business_overview",
        title: "Business overview",
        description: "Tenant inventory.",
        metrics: [
          {
            id: "connected_providers",
            label: "Connected providers",
            value: 2,
            unit: "providers",
            definition: "Cloud provider credentials stored for your tenant.",
            source: "provider_credentials table",
            as_of: "2026-12-26T12:00:00Z",
            data_basis: "live",
          },
          {
            id: "demo_records",
            label: "Demo records",
            value: 3,
            unit: "records",
            definition: "Clearly labelled simulated records.",
            source: "instances table where is_demo=true",
            as_of: "2026-12-26T12:00:00Z",
            data_basis: "demo",
          },
        ],
        charts: [],
      },
      {
        id: "cost_governance",
        title: "Cost governance",
        description: "Policy enforcement and unavailable billing metrics.",
        metrics: [
          {
            id: "cloud_spend_month_to_date",
            label: "Cloud spend (month to date)",
            value: null,
            unit: "currency",
            definition: "Requires provider billing APIs; no estimate is shown.",
            source: "not connected",
            as_of: "2026-12-26T12:00:00Z",
            data_basis: "unavailable",
            note: "Connect provider billing exports outside this app.",
          },
        ],
        charts: [
          {
            id: "policy_decisions",
            title: "Policy plan outcomes",
            description: "Allowed versus blocked plans.",
            unit: "evaluations",
            items: [
              { label: "Allowed plans", value: 4 },
              { label: "Blocked / failed plans", value: 2 },
            ],
          },
        ],
      },
    ],
    ...overrides,
  };
}

function installFetch(handler: (url: string) => Response) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push(url);
      return handler(url);
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Executive Command Center page", () => {
  it("renders sourced metrics with data-basis labels and refetches when filters change", async () => {
    const calls = installFetch(() => jsonResponse(overview()));
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ExecutivePage />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { level: 1, name: /Executive Command Center/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Business overview" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cost governance" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: /Connected providers: 2/i })).toBeInTheDocument();
    expect(screen.getAllByText("LIVE").length).toBeGreaterThan(0);
    expect(screen.getAllByText("DEMO").length).toBeGreaterThan(0);
    expect(screen.getAllByText("UNAVAILABLE").length).toBeGreaterThan(0);
    expect(screen.getByText(/Cloud provider credentials stored for your tenant/i)).toBeInTheDocument();
    expect(screen.getByText("not connected")).toBeInTheDocument();
    expect(screen.getByRole("article", { name: /Cloud spend \(month to date\): —/i })).toBeInTheDocument();
    expect(screen.getByText(/No estimate is shown/i)).toBeInTheDocument();
    expect(calls[0]).toBe("/api/executive/overview?window=7d&provider=all");

    // Charts use real response values.
    expect(screen.getByLabelText(/Allowed plans: 4 evaluations/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Blocked \/ failed plans: 2 evaluations/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "30 days" }));
    await waitFor(() => expect(calls).toContain("/api/executive/overview?window=30d&provider=all"));
    await user.selectOptions(screen.getByLabelText("Provider"), "aws");
    await waitFor(() => expect(calls).toContain("/api/executive/overview?window=30d&provider=aws"));
  });

  it("shows an error state with retry when the API fails", async () => {
    let fail = true;
    const calls = installFetch(() => {
      if (fail) {
        return jsonResponse({ error: { code: "internal_error", message: "Executive API unavailable." } }, 500);
      }
      return jsonResponse(overview());
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ExecutivePage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Executive API unavailable.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: /Try again/i }));
    expect(await screen.findByRole("heading", { name: "Business overview" })).toBeInTheDocument();
    expect(calls.length).toBeGreaterThanOrEqual(2);
  });

  it("renders an empty chart state instead of inventing values", async () => {
    const empty = overview({
      sections: [
        {
          id: "multi_cloud_operations",
          title: "Multi-cloud operations",
          description: "Inventory and operations.",
          metrics: [],
          charts: [
            {
              id: "operations_by_provider",
              title: "Operations by provider",
              description: "Recorded operations.",
              unit: "operations",
              items: [],
            },
          ],
        },
      ],
    });
    installFetch(() => jsonResponse(empty));
    render(
      <MemoryRouter>
        <ExecutivePage />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: "Multi-cloud operations" })).toBeInTheDocument();
    expect(screen.getByText("No data for this selection yet")).toBeInTheDocument();
    expect(screen.getByText("No metrics in this section")).toBeInTheDocument();
  });
});

describe("ErrorBoundary", () => {
  it("renders a recovery fallback when a child throws", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    function Explode(): never {
      throw new Error("boom");
    }
    render(
      <ErrorBoundary>
        <Explode />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Something went wrong/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reload the app/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Return to landing page/i })).toBeInTheDocument();
    consoleError.mockRestore();
  });
});
