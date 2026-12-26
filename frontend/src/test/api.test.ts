import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, setCsrfToken, setUnauthorizedHandler } from "../api";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

describe("apiFetch", () => {
  afterEach(() => {
    setCsrfToken(null);
    setUnauthorizedHandler(null);
    vi.unstubAllGlobals();
  });

  it("adds the CSRF header to mutating requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    setCsrfToken("csrf-123");

    await apiFetch("/api/credentials", { method: "POST", json: { provider: "aws" } });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/credentials");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("csrf-123");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("does not add the CSRF header to GET requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);
    setCsrfToken("csrf-123");

    await apiFetch("/api/instances");

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBeNull();
  });

  it("maps API error envelopes to ApiError", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ error: { code: "policy_blocked", message: "Blocked by policy.", details: { checks: [] } } }, 422),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/instances/plan", { method: "POST", json: {} })).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "policy_blocked",
      message: "Blocked by policy.",
    });
  });

  it("reports a network error when fetch rejects", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));

    await expect(apiFetch("/api/meta")).rejects.toBeInstanceOf(ApiError);
    await expect(apiFetch("/api/meta")).rejects.toMatchObject({ code: "network_error", status: 0 });
  });

  it("invokes the unauthorized handler for 401 responses on non-me endpoints", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ error: { code: "unauthorized", message: "Not signed in." } }, 401)),
    );

    await expect(apiFetch("/api/credentials")).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not invoke the unauthorized handler for /api/auth/me", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ error: { code: "unauthorized", message: "Not signed in." } }, 401)),
    );

    await expect(apiFetch("/api/auth/me")).rejects.toMatchObject({ status: 401 });
    expect(handler).not.toHaveBeenCalled();
  });
});
