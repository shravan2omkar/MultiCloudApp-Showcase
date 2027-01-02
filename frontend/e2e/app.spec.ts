import { expect, test } from "@playwright/test";

import { loginViaDev, uniqueEmail } from "./helpers";

test("public landing renders, protected routes redirect, and dev login/logout/workspace navigation work", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("explicit free-tier guardrails");
  await expect(page.getByRole("link", { name: "Sign in" }).first()).toBeVisible();
  await expect(page.getByText("explicit free-tier guardrails.")).toBeVisible();

  await page.goto("/app/executive");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Google sign-in not configured" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "GitHub sign-in not configured" })).toBeDisabled();
  await expect(page.getByText("Local development only")).toBeVisible();

  const email = uniqueEmail("nav");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Display name").fill("Navigation Owner");
  await page.getByRole("button", { name: "Sign in locally" }).click();

  // Returning to the originally requested protected page after sign-in.
  await expect(page).toHaveURL(/\/app\/executive$/);
  await expect(page.getByRole("heading", { level: 1, name: "Executive Command Center" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Business overview" })).toBeVisible();

  const primaryNav = page.getByRole("navigation", { name: "Primary navigation" });

  await primaryNav.getByRole("link", { name: "Free-tier policy" }).click();
  await expect(page).toHaveURL(/\/app\/policy$/);
  await expect(page.getByRole("heading", { level: 1, name: "Free-tier policy" })).toBeVisible();
  await expect(page.getByText(/Catalog version 2026-12-26\.1/)).toBeVisible();

  await primaryNav.getByRole("link", { name: "Instances" }).click();
  await expect(page).toHaveURL(/\/app\/instances$/);
  await expect(page.getByRole("heading", { level: 1, name: "Instances" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No instances yet" })).toBeVisible();

  await primaryNav.getByRole("link", { name: "Help & docs" }).click();
  await expect(page).toHaveURL(/\/app\/help$/);
  await expect(page.getByRole("heading", { level: 1, name: "Help & docs" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  // Session was revoked server-side; a protected route must redirect again.
  await page.goto("/app");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("dashboard demo workflow seeds and clears labelled records, updates metrics, and records audit events", async ({
  page,
}) => {
  await loginViaDev(page, "demo");
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();

  const providersStat = page.locator(".stat-card").filter({ hasText: "Connected providers" });
  const demoStat = page.locator(".stat-card").filter({ hasText: "Demo records" });
  await expect(providersStat.locator(".stat-value")).toHaveText("0 / 3");
  await expect(demoStat.locator(".stat-value")).toHaveText("0");

  const demoCard = page.locator("section.card").filter({ has: page.getByRole("heading", { name: "Demo mode" }) });
  await demoCard.getByRole("button", { name: "Seed demo instances" }).click();
  await expect(
    page.getByText("Demo data only - not real cloud resources. No cloud provider was contacted.", { exact: true }),
  ).toBeVisible();
  await expect(demoStat.locator(".stat-value")).toHaveText("3");

  const primaryNav = page.getByRole("navigation", { name: "Primary navigation" });
  await primaryNav.getByRole("link", { name: "Instances" }).click();
  await expect(page).toHaveURL(/\/app\/instances$/);
  await expect(page.getByRole("heading", { level: 1, name: "Instances" })).toBeVisible();
  await expect(page.getByText("Demo data", { exact: true })).toBeVisible();
  await expect(page.locator("table.data-table tbody tr")).toHaveCount(3);
  await expect(page.locator("table.data-table tbody .badge", { hasText: "DEMO DATA" })).toHaveCount(3);
  await expect(page.getByRole("heading", { name: "Instances (3)" })).toBeVisible();

  await page.getByRole("button", { name: "Clear demo records" }).click();
  await expect(
    page.getByText("Removed 3 demo record(s). Real cloud resources were not touched.", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "No instances yet" })).toBeVisible();

  await primaryNav.getByRole("link", { name: "Audit logs" }).click();
  await expect(page).toHaveURL(/\/app\/audit$/);
  await expect(page.getByRole("heading", { level: 1, name: "Audit logs & operations" })).toBeVisible();
  await expect(page.getByText("demo.seed", { exact: true })).toBeVisible();
  await expect(page.getByText("demo.clear", { exact: true })).toBeVisible();
});

test("Executive Command Center renders all seven sections with honest data-basis labels and working filters", async ({
  page,
}) => {
  await loginViaDev(page, "exec");
  const primaryNav = page.getByRole("navigation", { name: "Primary navigation" });
  await primaryNav.getByRole("link", { name: "Executive Command Center" }).click();
  await expect(page).toHaveURL(/\/app\/executive$/);
  await expect(page.getByRole("heading", { level: 1, name: "Executive Command Center" })).toBeVisible();

  for (const title of [
    "Business overview",
    "Reliability",
    "Multi-cloud operations",
    "Security & governance",
    "Cost governance",
    "Automation & productivity",
    "Deployment & incidents",
  ]) {
    await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();
  }

  await expect(page.getByText("LIVE", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("UNAVAILABLE", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("article", { name: /Connected providers: 0/i })).toBeVisible();
  await expect(page.getByRole("article", { name: /Demo records: 0/i })).toBeVisible();

  // Metrics that require external billing/incident integrations show no invented value.
  const spendCard = page.getByRole("article", { name: /Cloud spend \(month to date\): —/i });
  await expect(spendCard).toBeVisible();
  await expect(spendCard).toContainText("UNAVAILABLE");
  await expect(spendCard).toContainText("not connected");
  await expect(spendCard).toContainText("No billing integration is connected");
  await expect(page.getByRole("article", { name: /Formal incident records: —/i })).toBeVisible();
  await expect(page.getByRole("article", { name: /Manual effort saved: —/i })).toBeVisible();

  const thirtyDayResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/executive/overview") &&
      response.url().includes("window=30d") &&
      response.url().includes("provider=all"),
  );
  await page.getByRole("button", { name: "30 days" }).click();
  expect((await thirtyDayResponse).ok()).toBeTruthy();

  const awsResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/executive/overview") &&
      response.url().includes("window=30d") &&
      response.url().includes("provider=aws"),
  );
  await page.getByRole("combobox", { name: "Provider", exact: true }).selectOption("aws");
  expect((await awsResponse).ok()).toBeTruthy();

  await expect(page.getByRole("article", { name: /AWS real instances: 0/i })).toBeVisible();
  // Zero-value chart data renders an explicit empty state rather than bars.
  await expect(page.getByText("No data for this selection yet").first()).toBeVisible();
  await expect(page.getByText(/Generated .*Environment development/)).toBeVisible();
});

test("dashboard and Executive API failures show recoverable error states", async ({ page }) => {
  let failDashboard = true;
  await page.route("**/api/dashboard", async (route) => {
    if (failDashboard) {
      await route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "unavailable", message: "Dashboard service unavailable (E2E simulated)." },
        }),
      });
      return;
    }
    await route.continue();
  });

  await loginViaDev(page, "errors");
  await expect(page.getByRole("alert")).toContainText("Dashboard service unavailable (E2E simulated).");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();

  failDashboard = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Connected providers", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.unroute("**/api/dashboard");

  let failExecutive = true;
  await page.route("**/api/executive/overview*", async (route) => {
    if (failExecutive) {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "internal_error", message: "Executive metrics unavailable (E2E simulated)." },
        }),
      });
      return;
    }
    await route.continue();
  });

  await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: "Executive Command Center" }).click();
  await expect(page.getByRole("alert")).toContainText("Executive metrics unavailable (E2E simulated).");

  failExecutive = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Business overview" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.unroute("**/api/executive/overview*");
});

test("mobile layout exposes keyboard-accessible navigation and avoids horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginViaDev(page, "mobile");

  const toggle = page.getByRole("button", { name: "Toggle navigation" });
  const primaryNav = page.getByRole("navigation", { name: "Primary navigation" });
  const executiveLink = primaryNav.getByRole("link", { name: "Executive Command Center" });

  await expect(toggle).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(executiveLink).not.toBeInViewport();

  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(executiveLink).toBeInViewport();

  await executiveLink.click();
  await expect(page).toHaveURL(/\/app\/executive$/);
  await expect(page.getByRole("heading", { level: 1, name: "Executive Command Center" })).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");

  const horizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(horizontalOverflow).toBeLessThanOrEqual(1);

  // Keyboard users can reveal and activate the first skip link.
  await page.goto("/app");
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();
  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await expect(skipLink).toBeInViewport();

  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
});
