#!/usr/bin/env node
/* Capture detector-discovery screenshots and a short video demo for the README.

   Usage:
     node web/scripts/capture_detector_discovery.mjs \
       --base-url http://127.0.0.1:8791 \
       --out docs/readme-screenshots \
       --user probe --password probe
*/
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const roots = [
  process.env.PLAYWRIGHT_NODE_MODULES,
  path.join(HERE, ".smoke", "node_modules"),
  path.join(process.cwd(), "node_modules"),
].filter(Boolean);
let pw = null;
for (const root of roots) {
  try { pw = createRequire(path.resolve(root) + path.sep)("playwright"); break; } catch { /* next */ }
}
if (!pw) { console.error("Cannot find playwright; set PLAYWRIGHT_NODE_MODULES."); process.exit(2); }

const args = {};
for (let i = 2; i < process.argv.length; i += 2) {
  args[process.argv[i].replace(/^--/, "").replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = process.argv[i + 1];
}
const BASE = args.baseUrl || "http://127.0.0.1:8791";
const OUT = path.resolve(args.out || "docs/readme-screenshots");
const USER = args.user || "probe";
const PASSWORD = args.password || "probe";
const VIDEO_OUT = path.resolve(args.videoOut || "docs/readme-screenshots");
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(VIDEO_OUT, { recursive: true });

const WIDTH = 1440;
const HEIGHT = 900;

async function login(page, base) {
  await page.goto(base + "/login/");
  await page.fill("#id_username", USER);
  await page.fill("#id_password", PASSWORD);
  await Promise.all([
    page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15000 }),
    page.click('[data-testid="signin-submit-button"]'),
  ]);
}

const browser = await pw.chromium.launch({ headless: true });

try {
  // --- Screenshot capture ---
  const ctx = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT },
    reducedMotion: "reduce",
    deviceScaleFactor: 2,
  });
  const page = await ctx.newPage();

  console.log("Logging in...");
  await login(page, BASE);

  // Navigate to detector discovery
  console.log("Navigating to detector discovery...");
  await page.goto(`${BASE}/detectors/discover`);
  await page.waitForTimeout(1500);

  // Screenshot 1: Empty wizard (step 1)
  console.log("Capture: discovery-step1-role-goal");
  await page.screenshot({ path: path.join(OUT, "07-discovery-step1-role-goal.png") });

  // Click "Load O&M example" to populate the form
  console.log("Loading O&M example...");
  await page.click("#example");
  await page.waitForTimeout(1000);

  // Screenshot 2: Step 2 - Asset & failure (navigate to it)
  const step2 = page.locator('[data-step="1"]');
  await step2.click();
  await page.waitForTimeout(500);
  console.log("Capture: discovery-step2-asset-failure");
  await page.screenshot({ path: path.join(OUT, "08-discovery-step2-asset-failure.png") });

  // Screenshot 3: Step 3 - Environment & sensors
  const step3 = page.locator('[data-step="2"]');
  await step3.click();
  await page.waitForTimeout(500);
  console.log("Capture: discovery-step3-environment-sensors");
  await page.screenshot({ path: path.join(OUT, "09-discovery-step3-environment-sensors.png") });

  // Screenshot 4: Step 4 - Data in/out
  const step4 = page.locator('[data-step="3"]');
  await step4.click();
  await page.waitForTimeout(500);
  console.log("Capture: discovery-step4-data-in-out");
  await page.screenshot({ path: path.join(OUT, "10-discovery-step4-data-in-out.png") });

  // Screenshot 5: Step 5 - Generate HUD (full page with scene + JSON)
  const step5 = page.locator('[data-step="4"]');
  await step5.click();
  await page.waitForTimeout(800);
  console.log("Capture: discovery-step5-generate-hud");
  await page.screenshot({ path: path.join(OUT, "11-discovery-step5-generate-hud.png"), fullPage: true });

  // Screenshot 6: HUD preview close-up (scroll to the quick-hud section)
  await page.locator(".quick-hud").scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  console.log("Capture: discovery-hud-preview-closeup");
  await page.screenshot({ path: path.join(OUT, "12-discovery-hud-preview-closeup.png") });

  // Screenshot 7: Dark mode (toggle theme)
  await page.click("[data-theme-toggle]");
  await page.waitForTimeout(500);
  console.log("Capture: discovery-dark-mode");
  await page.screenshot({ path: path.join(OUT, "13-discovery-dark-mode.png") });

  await ctx.close();

  // --- Video capture ---
  console.log("Starting video recording...");
  const videoCtx = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    reducedMotion: "reduce",
    deviceScaleFactor: 1,
    recordVideo: {
      dir: VIDEO_OUT,
      size: { width: 1920, height: 1080 },
    },
  });
  const videoPage = await videoCtx.newPage();

  await login(videoPage, BASE);
  await videoPage.goto(`${BASE}/detectors/discover`);
  await videoPage.waitForTimeout(1000);

  // Start recording: click through the wizard with the example loaded
  await videoPage.click("#example");
  await videoPage.waitForTimeout(2000);

  // Step through each panel
  for (let s = 1; s <= 4; s++) {
    await videoPage.click(`[data-step="${s}"]`);
    await videoPage.waitForTimeout(2500);
  }

  // Back to step 0 and scroll through the preview sections
  await videoPage.click('[data-step="0"]');
  await videoPage.waitForTimeout(1000);

  // Scroll down to show the wiring and JSON
  await videoPage.evaluate(() => window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" }));
  await videoPage.waitForTimeout(2000);
  await videoPage.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
  await videoPage.waitForTimeout(1000);

  // Toggle dark mode
  await videoPage.click("[data-theme-toggle]");
  await videoPage.waitForTimeout(1500);

  await videoCtx.close();

  // Find the recorded video file
  const videoFiles = fs.readdirSync(VIDEO_OUT)
    .filter((f) => f.endsWith(".webm"))
    .map((f) => ({ f, mtime: fs.statSync(path.join(VIDEO_OUT, f)).mtimeMs }))
    .sort((a, b) => b.mtime - a.mtime);

  if (videoFiles.length > 0) {
    const webmPath = path.join(VIDEO_OUT, videoFiles[0].f);
    const mp4Path = path.join(VIDEO_OUT, "detector-discovery-demo.mp4");
    console.log(`Converting video: ${webmPath} -> ${mp4Path}`);

    const { execSync } = await import("node:child_process");
    execSync(
      `ffmpeg -y -i "${webmPath}" -c:v libx264 -pix_fmt yuv420p -movflags +faststart -vf "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2" "${mp4Path}"`,
      { stdio: "inherit" }
    );

    // Clean up webm
    fs.unlinkSync(webmPath);
    console.log(`Video saved: ${mp4Path}`);
  } else {
    console.error("No video file found.");
  }

  console.log("\n=== Capture complete ===");
  console.log(`Screenshots: ${OUT}`);
  console.log(`Video: ${VIDEO_OUT}`);
} catch (err) {
  console.error("Capture failed:", err.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
