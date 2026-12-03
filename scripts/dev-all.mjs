// Start the backend (FastAPI on :8000) and the web app (Next.js on :3000) together.
//   npm run dev:all
// Then open http://localhost:3000 — API calls are proxied to the backend.
// Press Ctrl+C once to stop both.

import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const backendDir = path.join(root, "backend");
const isWin = process.platform === "win32";

const venvPython = isWin
  ? path.join(backendDir, ".venv", "Scripts", "python.exe")
  : path.join(backendDir, ".venv", "bin", "python");
const python = existsSync(venvPython) ? venvPython : isWin ? "python" : "python3";

if (!existsSync(backendDir)) {
  console.error("[dev:all] backend/ folder not found next to package.json.");
  process.exit(1);
}
if (!existsSync(venvPython)) {
  console.warn(
    "[dev:all] backend/.venv not found, using the system Python.\n" +
      "          If the API fails to start, set it up once:\n" +
      "            cd backend\n" +
      "            python -m venv .venv\n" +
      (isWin ? "            .venv\\Scripts\\Activate.ps1\n" : "            source .venv/bin/activate\n") +
      "            pip install -r requirements.txt\n"
  );
}

const COLORS = { api: "\x1b[35m", web: "\x1b[36m" };
const children = [];
let stopping = false;

function prefixLines(stream, out, prefix) {
  let buffer = "";
  stream.on("data", (chunk) => {
    buffer += chunk.toString();
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";
    for (const line of lines) out.write(`${prefix}${line}\n`);
  });
  stream.on("end", () => {
    if (buffer) out.write(`${prefix}${buffer}\n`);
  });
}

function start(name, command, args, options) {
  const prefix = `${COLORS[name]}[${name}]\x1b[0m `;
  const child = spawn(command, args, {
    stdio: ["ignore", "pipe", "pipe"],
    detached: !isWin, // own process group on macOS/Linux so we can stop its children too
    env: { ...process.env, FORCE_COLOR: "1" },
    ...options,
  });
  prefixLines(child.stdout, process.stdout, prefix);
  prefixLines(child.stderr, process.stderr, prefix);
  child.on("error", (err) => {
    console.error(`${prefix}failed to start: ${err.message}`);
    if (name === "api") console.error(`${prefix}is Python installed and on PATH?`);
    shutdown(1);
  });
  child.on("exit", (code) => {
    if (!stopping) {
      console.log(`${prefix}stopped (exit code ${code}). Stopping the other process too.`);
      shutdown(code ?? 1);
    }
  });
  children.push(child);
}

function shutdown(code) {
  if (stopping) return;
  stopping = true;
  for (const child of children) {
    if (child.exitCode !== null || !child.pid) continue;
    try {
      if (isWin) spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
      else process.kill(-child.pid, "SIGTERM");
    } catch {
      // already gone
    }
  }
  setTimeout(() => process.exit(code), 800);
}

process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));

start("api", python, ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"], {
  cwd: backendDir,
});
start("web", isWin ? "npm.cmd" : "npm", ["run", "dev"], { cwd: root, shell: isWin });

console.log("\n  Web app : http://localhost:3000\n  API docs: http://localhost:8000/docs\n");
