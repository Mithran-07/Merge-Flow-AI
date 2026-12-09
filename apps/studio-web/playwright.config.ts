import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { defineConfig } from "@playwright/test";

function resolveCachedChromiumExecutable(): string | undefined {
  const fromEnv = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  if (fromEnv && fs.existsSync(fromEnv)) return fromEnv;
  const cacheDir = path.join(os.homedir(), "Library", "Caches", "ms-playwright");
  if (!fs.existsSync(cacheDir)) return undefined;
  const dirs = fs.readdirSync(cacheDir).sort().reverse();
  for (const d of dirs) {
    if (d.startsWith("chromium_headless_shell-")) {
      const cand = path.join(cacheDir, d, "chrome-headless-shell-mac-arm64", "chrome-headless-shell");
      if (fs.existsSync(cand)) return cand;
    }
  }
  return undefined;
}

const executablePath = resolveCachedChromiumExecutable();

export default defineConfig({
  testDir: "./e2e",
  timeout: 60000,
  retries: 0,
  use: {
    baseURL: process.env.MERGEFLOW_E2E_URL || "http://127.0.0.1:8420",
    headless: true,
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    ...(executablePath ? { launchOptions: { executablePath } } : {}),
  },
  reporter: [["list"]],
});
