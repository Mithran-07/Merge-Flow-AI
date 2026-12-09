import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = process.env.MERGEFLOW_E2E_SCREENSHOT_DIR
  ? path.resolve(process.env.MERGEFLOW_E2E_SCREENSHOT_DIR)
  : path.resolve(__dirname, "../../../tmp/e2e_screenshots");
const MAIN_URL = process.env.MERGEFLOW_E2E_URL || "http://127.0.0.1:8420";
const UNAVAIL_URL = process.env.MERGEFLOW_E2E_UNAVAILABLE_URL || "http://127.0.0.1:8421";

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

function attachErrorGuards(page: Page) {
  const consoleErrors: string[] = [];
  const apiErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => {
    consoleErrors.push(String(err));
  });
  page.on("response", (res) => {
    if (res.url().includes("/api/v1/") && res.status() >= 500) {
      apiErrors.push(`${res.status()} ${res.url()}`);
    }
  });
  return { consoleErrors, apiErrors };
}

test.describe("MergeFlow Studio Warm Minimalism End-to-End Verification", () => {
  test("Verifies all 10 Warm Cream workspaces, 2D Graph + Accessible Table, Agent Runs, Repairs, Verification, Benchmarks, Evidence, Responsive & Search", async ({
    page,
  }) => {
    const { consoleErrors, apiErrors } = attachErrorGuards(page);
    const nav = page.getByRole("navigation", { name: "Primary Navigation" });

    // 1. Default Warm Cream Overview
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(MAIN_URL, { waitUntil: "networkidle" });
    await expect(page.locator("html")).toHaveClass(/light/);
    await expect(page.getByRole("heading", { name: "Better code, together." })).toBeVisible();
    await expect(page.getByText(/Held-Out 0\/24 — NO_DEMONSTRATED_ADVANTAGE/)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "01_overview_cream_1440.png"), fullPage: true });

    // Search Command Palette (Cmd+K / button)
    await page.getByRole("button", { name: "Open Command Palette" }).click();
    const cmdInput = page.getByLabel("Command palette search");
    await expect(cmdInput).toBeVisible();
    await cmdInput.fill("MF-001");
    await expect(page.getByText(/MF-001 — Product Price Cache/)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(cmdInput).not.toBeVisible();

    // Responsive check across desktop, laptop, tablet, mobile
    for (const vp of [
      { width: 1920, height: 1080 },
      { width: 1440, height: 900 },
      { width: 1280, height: 800 },
      { width: 1024, height: 768 },
      { width: 768, height: 1024 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(vp);
      await page.waitForTimeout(100);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      );
      expect(overflow, `Viewport ${vp.width}x${vp.height} overflowed`).toBe(false);
    }

    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole("button", { name: "Open navigation menu" })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "11_mobile_overview_390.png"), fullPage: true });
    await page.setViewportSize({ width: 1440, height: 900 });

    // 2. Repositories -> run real CP2 Change Intelligence
    await nav.getByRole("link", { name: "Repositories" }).click();
    await expect(page.getByRole("heading", { name: "Repositories" })).toBeVisible();
    await page.getByRole("table").getByText("MF-001 — Product Price Cache and Bulk Price Updates").click();
    await expect(page.getByText("app/store.py").first()).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "02_repositories.png"), fullPage: true });

    await page.getByRole("button", { name: /Run CP2 Change Intelligence/i }).click();
    await page.waitForURL(/\/intelligence\?analysis_id=/, { timeout: 25000 });
    await expect(page.getByRole("heading", { name: "Change Intelligence" })).toBeVisible();
    await expect(page.getByText(/heuristic_priority_score/).first()).toBeVisible();
    await expect(page.getByText(/class ProductStore/).first()).toBeVisible();
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "03_intelligence_2d.png"), fullPage: true });

    // Switch 2D Flow -> Accessible Table
    await page.getByRole("button", { name: /Accessible Table/i }).click();
    await expect(page.getByText(/sql_table:products/).first()).toBeVisible();
    await page.getByText(/sql_table:products/).first().click();

    // 3. Agent Runs + bounded mock execution
    await nav.getByRole("link", { name: "Agent Runs" }).click();
    await expect(page.getByRole("heading", { name: "Agent Runs" })).toBeVisible();
    await page.getByRole("button", { name: /Launch Agent Run/i }).click();
    await page.getByLabel("Provider").selectOption("mock");
    await page.getByRole("button", { name: /Start Bounded Run/i }).click();
    await expect(page.getByText(/VERIFIED_FOR_SCOPE|COMPLETED/).first()).toBeVisible({ timeout: 25000 });
    await page.waitForTimeout(350);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "04_agents.png"), fullPage: true });

    // 4. Repairs
    await nav.getByRole("link", { name: "Repairs" }).click();
    await expect(page.getByRole("heading", { name: "Repairs" })).toBeVisible();
    await page.getByLabel("Select run for repair inspection").selectOption("MF-001_graph-joint_50618226");
    await expect(page.getByText(/Candidate Refinement Lineage/).first()).toBeVisible();
    await expect(page.getByText(/Unified Patch Diff/).first()).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "05_repairs.png"), fullPage: true });

    // 5. Performance
    await nav.getByRole("link", { name: "Performance" }).click();
    await expect(page.getByRole("heading", { name: "Performance" })).toBeVisible();
    await expect(page.getByText(/12 → 5/).first()).toBeVisible();
    await expect(page.getByText(/-16\.16%/).first()).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "06_performance.png"), fullPage: true });

    // 6. Verification + local review persistence
    await nav.getByRole("link", { name: "Verification" }).click();
    await expect(page.getByRole("heading", { name: "Verification" })).toBeVisible();
    const reviewNote = "Warm Minimalism verified locally via Playwright";
    await page.getByPlaceholder(/Enter reviewer verification notes/i).fill(reviewNote);
    await page.getByRole("button", { name: /Save Human Review Marker/i }).click();
    await expect(page.getByText(/Human review marker saved locally/i)).toBeVisible();
    await page.reload({ waitUntil: "networkidle" });
    await expect(page.getByText(reviewNote).first()).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "07_verification.png"), fullPage: true });

    // 7. Benchmarks
    await nav.getByRole("link", { name: "Benchmarks" }).click();
    await expect(page.getByRole("heading", { name: "Benchmarks" })).toBeVisible();
    await expect(page.getByText("0 / 24").first()).toBeVisible();
    await page.getByRole("button", { name: /Generate Frozen Dry-Run Plan/i }).click();
    await expect(page.getByText(/MF-018 \(UNSUPPORTED_TEXTUAL_CONFLICT\)/).first()).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "08_benchmarks.png"), fullPage: true });

    // 8. Evidence & Receipt SHA-256 verification
    await nav.getByRole("link", { name: "Evidence" }).click();
    await expect(page.getByRole("heading", { name: "Evidence" })).toBeVisible();
    await page.getByRole("button", { name: /Verify Receipt/i }).first().click();
    await expect(page.getByText("RECEIPT_VALID").first()).toBeVisible();
    await page.getByRole("table").nth(1).locator("tbody tr").first().click();
    await expect(page.getByRole("link", { name: /Download Sanitized Copy/i })).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "09_evidence.png"), fullPage: true });

    // 9. Settings
    await nav.getByRole("link", { name: "Settings" }).click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
    await expect(page.getByLabel("Color Theme")).toHaveValue("light");
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "10_settings.png"), fullPage: true });

    expect(consoleErrors, `Console errors: ${consoleErrors.join("; ")}`).toEqual([]);
    expect(apiErrors, `API 5xx errors: ${apiErrors.join("; ")}`).toEqual([]);
  });

  test("Degrades gracefully when Docker and Ollama are unavailable (host fallback disabled)", async ({ page }) => {
    const { consoleErrors } = attachErrorGuards(page);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${UNAVAIL_URL}/agents`, { waitUntil: "networkidle" });
    await expect(page.getByText(/Docker Unavailable/i).first()).toBeVisible();
    await expect(page.getByText(/Host Fallback Disabled/i).first()).toBeVisible();

    await page.getByRole("button", { name: /Launch Agent Run/i }).click();
    await expect(page.getByRole("button", { name: /Start Bounded Run/i })).toBeDisabled();

    await page.goto(`${UNAVAIL_URL}/settings`, { waitUntil: "networkidle" });
    await expect(page.getByText(/Runtime Prerequisites Degraded/i)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "12_settings_unavailable.png"), fullPage: true });
    expect(consoleErrors).toEqual([]);
  });
});
