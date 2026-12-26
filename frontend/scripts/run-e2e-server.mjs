import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(scriptDir, "..");
const repoRoot = path.resolve(frontendDir, "..");
const mode = process.argv[2] === "production" ? "production" : "dev";
const port = process.argv[3] ?? (mode === "production" ? "5056" : "5055");

const candidates = [
  process.env.E2E_PYTHON,
  path.join(repoRoot, "backend", ".venv", "Scripts", "python.exe"),
  path.join(repoRoot, "backend", ".venv", "bin", "python"),
  "python",
  "python3",
].filter(Boolean);

const python = candidates.find(
  (candidate) => candidate === "python" || candidate === "python3" || existsSync(candidate),
);
if (!python) {
  console.error("No Python interpreter found for E2E server. Set E2E_PYTHON or create backend/.venv.");
  process.exit(1);
}

const serverScript = path.join(repoRoot, "backend", "scripts", "e2e_server.py");
const child = spawn(python, [serverScript, "--mode", mode, "--port", port], {
  cwd: repoRoot,
  env: process.env,
  stdio: "inherit",
});

function shutdown(signal) {
  if (!child.killed) child.kill(signal);
}

process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));
child.on("error", (error) => {
  console.error(`Failed to start E2E server: ${error.message}`);
  process.exit(1);
});
child.on("exit", (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code ?? 1);
});
