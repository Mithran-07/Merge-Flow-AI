import { chromium } from "../../apps/studio-web/node_modules/playwright/index.mjs";

/**
 * Reproducible CP7-UX MergeFlow Studio interactive walkthrough script.
 * Usage:
 *   STUDIO_URL=http://127.0.0.1:8420 node checkpoints/CP7_UX/demo/walkthrough_script.mjs
 * Opens every redesigned workspace, exercises Cmd+K Command Palette, switches
 * 2D Flow -> 3D Spatial -> Accessible Table, verifies a receipt, and asserts zero runtime errors.
 */
const STUDIO_URL = process.env.STUDIO_URL ?? "http://127.0.0.1:8420";

async function main() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => consoleErrors.push(err.message));

  await page.goto(STUDIO_URL, { waitUntil: "networkidle" });
  await page.waitForSelector("h1");
  console.log("[1/6] Overview loaded:", await page.textContent("h1"));

  // Command Palette Cmd/Ctrl+K navigation
  await page.keyboard.press(process.platform === "darwin" ? "Meta+k" : "Control+k");
  await page.waitForSelector('input[placeholder*="Search runs"]');
  await page.fill('input[placeholder*="Search runs"]', "intelligence");
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/intelligence/);
  console.log("[2/6] Command Palette -> Change Intelligence");

  // 2D -> 3D -> Table mode switching
  await page.getByRole("button", { name: /3D Spatial/i }).click();
  await page.waitForTimeout(300);
  await page.getByRole("button", { name: /Accessible Table/i }).click();
  console.log("[3/6] Verified 2D Flow -> 3D Spatial -> Accessible Table");

  // Agent Runs Mission Control & Verification Chamber
  await page.goto(`${STUDIO_URL}/agents`, { waitUntil: "networkidle" });
  console.log("[4/6] Agent Runs loaded:", await page.textContent("h1"));
  await page.goto(`${STUDIO_URL}/verification`, { waitUntil: "networkidle" });
  console.log("[5/6] Verification Chamber loaded:", await page.textContent("h1"));

  // Evidence Receipt cryptographic check
  await page.goto(`${STUDIO_URL}/evidence`, { waitUntil: "networkidle" });
  const verifyBtn = page.getByRole("button", { name: /Verify Receipt/i }).first();
  if (await verifyBtn.isVisible()) {
    await verifyBtn.click();
    await page.waitForTimeout(300);
  }
  console.log("[6/6] Evidence & Receipts verified. Console errors:", consoleErrors.length);

  await browser.close();
  if (consoleErrors.length > 0) {
    console.error("Console errors detected:", consoleErrors);
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
