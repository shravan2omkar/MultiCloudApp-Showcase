import { expect, test } from "@playwright/test";

test.use({ baseURL: "http://127.0.0.1:5056" });

test("production configuration hides development sign-in and serves secure health/readiness contracts", async ({
  page,
  request,
}) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Google sign-in not configured" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "GitHub sign-in not configured" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Sign in securely" })).toBeVisible();
  await expect(page.getByLabel("Email address")).toBeVisible();
  await expect(page.getByText("Development sign-in")).toHaveCount(0);
  await expect(page.getByLabel("Email", { exact: true })).toHaveCount(0);
  await expect(page.getByText("This form is disabled in production")).toHaveCount(0);

  const providersResponse = await request.get("/api/auth/providers");
  expect(providersResponse.status()).toBe(200);
  expect(await providersResponse.json()).toEqual({
    providers: { google: false, github: false, dev: false },
  });

  const health = await request.get("/health");
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ status: "ok", alive: true, environment: "production" });
  expect(health.headers()["cache-control"]).toContain("no-store");
  expect(health.headers()["x-content-type-options"]).toBe("nosniff");
  expect(health.headers()["x-frame-options"]).toBe("DENY");
  expect(health.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(health.headers()["x-request-id"]).toBeTruthy();
  expect(health.headers()["x-correlation-id"]).toBeTruthy();

  const ready = await request.get("/ready");
  expect(ready.status()).toBe(200);
  const readyBody = await ready.json();
  expect(readyBody).toMatchObject({
    status: "ok",
    ready: true,
    database: "ok",
    checks: { database: { status: "ok" }, schema: { status: "ok", missing_tables: [] } },
    monitoring: { sentry: { configured: false }, log_drain: { configured: false } },
  });
  expect(readyBody.version).toBeTruthy();
  expect(readyBody.release).toBe("e2e-production");

  const compat = await request.get("/api/health");
  expect(compat.status()).toBe(200);
  expect(await compat.json()).toMatchObject({ ready: true, database: "ok" });

  const devLogin = await request.post("/api/auth/dev-login", {
    data: { email: "prod-e2e@example.com", name: "Production E2E" },
  });
  expect(devLogin.status()).toBe(404);
  expect((await devLogin.json()).error.code).toBe("not_found");

  const protectedResponse = await request.get("/api/executive/overview");
  expect(protectedResponse.status()).toBe(401);
  expect((await protectedResponse.json()).error.code).toBe("not_authenticated");

  const missingAsset = await request.get("/assets/does-not-exist-e2e.js");
  expect(missingAsset.status()).toBe(404);

  const spa = await request.get("/app/executive");
  expect(spa.status()).toBe(200);
  expect(spa.headers()["content-type"]).toContain("text/html");
  expect(await spa.text()).toContain('id="root"');
});
