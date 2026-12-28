import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { AuthProvider } from "../auth";

const ANON_ME = {
  authenticated: false,
  user: null,
  csrf_token: null,
  providers: { google: false, github: false, dev: false },
  demo_mode_enabled: true,
};

function renderApp(initialPath: string) {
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

describe("Public Demo & Architecture page", () => {
  it("loads unauthenticated, shows navigation and presentation links", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(ANON_ME),
    })));
    renderApp("/app/demo");

    expect(await screen.findByRole("heading", { level: 1, name: "Demo & Architecture" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Demo & Architecture" })).toHaveAttribute("href", "/app/demo");
    expect(screen.getByRole("link", { name: "AI Intelligence Roadmap" })).toHaveAttribute("href", "/app/ai-roadmap");
    expect(screen.getByRole("link", { name: /Download Presentation \(PPTX\)/i })).toHaveAttribute(
      "href",
      "/presentation/MultiCloud_Control_Center_Demo.pptx",
    );
    expect(screen.getByRole("link", { name: /Download Presentation \(PDF\)/i })).toHaveAttribute(
      "href",
      "/presentation/MultiCloud_Control_Center_Demo.pdf",
    );
    expect(screen.getByRole("button", { name: "Hide Architecture" })).toBeInTheDocument();
  });

  it("supports guided demo start, next, previous, restart and exit without provisioning", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(ANON_ME),
    })));
    const user = userEvent.setup();
    renderApp("/app/demo");
    await screen.findByRole("heading", { level: 1, name: "Demo & Architecture" });

    await user.click(screen.getAllByRole("button", { name: "Start Guided Demo" })[0]);
    expect(await screen.findByText(/Step 1 of 9/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(screen.getByRole("img", { name: /Landing page and project framing/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText(/Step 2 of 9/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Restart Demo" }));
    expect(await screen.findByText(/Step 1 of 9/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Exit Demo" }));
    expect(screen.queryByText(/Step 1 of 9/i)).not.toBeInTheDocument();

    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.filter((url) => url.includes("/api/instances"))).toHaveLength(0);
  });
});

describe("Public AI Intelligence Roadmap page", () => {
  it("loads unauthenticated with honest PLANNED labels and five agent cards", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(ANON_ME),
    })));
    renderApp("/app/ai-roadmap");

    expect(await screen.findByRole("heading", { level: 1, name: "MultiCloudApp Intelligence" })).toBeInTheDocument();
    expect(screen.getByText(/CONCEPT PREVIEW — NOT AN ACTIVE AI CHATBOT/i)).toBeInTheDocument();
    expect(screen.getByText(/PLANNED — NOT YET IMPLEMENTED/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Knowledge Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Operations Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Engineering Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cost Intelligence Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Interview Coach Agent" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("keeps protected application routes behind authentication", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(ANON_ME),
    })));
    renderApp("/app/audit");
    expect(await screen.findByRole("heading", { name: /^Sign in$/i })).toBeInTheDocument();
  });
});
