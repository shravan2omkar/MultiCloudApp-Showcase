// Capture genuine screenshots of the current local revision.
// Usage: node scripts/capture-showcase-screenshots.mjs <baseUrl> <outDir>
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const baseUrl = process.argv[2] ?? "http://127.0.0.1:5057";
const outDir = path.resolve(process.argv[3] ?? "../docs/demo-assets/showcase-2027-01-02");
await mkdir(outDir, { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
const page = await context.newPage();

async function shot(name) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(outDir, `${name}.png`), fullPage: true });
  console.log(`captured ${name}.png`);
}

// Public pages
await page.goto(`${baseUrl}/`, { waitUntil: "networkidle" });
await shot("01-landing");

await page.goto(`${baseUrl}/app/demo`, { waitUntil: "networkidle" });
await shot("02-demo-architecture");

await page.goto(`${baseUrl}/app/ai-roadmap`, { waitUntil: "networkidle" });
await page.getByText(/Status vocabulary:/i).waitFor({ timeout: 15000 });
await shot("03-ai-roadmap");

await page.goto(`${baseUrl}/login`, { waitUntil: "networkidle" });
await shot("04-login");

await page.goto(`${baseUrl}/register`, { waitUntil: "networkidle" });
await shot("05-register");

// Dev login for authenticated workspace pages
await page.goto(`${baseUrl}/login`, { waitUntil: "networkidle" });
await page.getByLabel("Email", { exact: true }).fill(`showcase-${Date.now()}@example.com`);
await page.getByLabel("Display name").fill("Showcase Owner");
await page.getByRole("button", { name: "Sign in locally" }).click();
await page.waitForURL(/\/app$/, { timeout: 15000 });
await shot("06-dashboard");

await page.goto(`${baseUrl}/app/executive`, { waitUntil: "networkidle" });
await shot("07-executive");

await page.goto(`${baseUrl}/app/agent`, { waitUntil: "networkidle" });
await page.getByText(/Knowledge and rule-based assistance active\./i).waitFor({ timeout: 15000 });
await shot("08-agent-overview");
await page.getByLabel(/Your question/i).fill("Is AWS connected?");
await page.getByRole("button", { name: "Send question" }).click();
await page.locator(".agent-answer").first().waitFor({ timeout: 15000 });
await shot("09-agent-answer");
await page.getByRole("tab", { name: "Capability registry" }).click();
await page.getByText("Encrypted credential vault").waitFor({ timeout: 15000 });
await shot("10-agent-capabilities");

await page.goto(`${baseUrl}/app/monitoring`, { waitUntil: "networkidle" });
await page.getByRole("heading", { level: 1, name: "Monitoring & Incident Detection" }).waitFor({ timeout: 15000 });
await shot("11-monitoring");

await page.goto(`${baseUrl}/app/providers`, { waitUntil: "networkidle" });
await shot("12-providers");

// Mobile viewport
const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true });
const mpage = await mobile.newPage();
await mpage.goto(`${baseUrl}/app/ai-roadmap`, { waitUntil: "networkidle" });
await mpage.getByText(/Status vocabulary:/i).waitFor({ timeout: 15000 });
await mpage.screenshot({ path: path.join(outDir, "13-ai-roadmap-mobile.png"), fullPage: true });
console.log("captured 13-ai-roadmap-mobile.png");
await mpage.goto(`${baseUrl}/login`, { waitUntil: "networkidle" });
await mpage.screenshot({ path: path.join(outDir, "14-login-mobile.png"), fullPage: true });
console.log("captured 14-login-mobile.png");

await mobile.close();
await browser.close();
