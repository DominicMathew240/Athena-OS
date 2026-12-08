#!/usr/bin/env node
/* Capture the Challenge 02: Safer Urban Mobility walkthrough as REAL browser video
   with on-screen captions (no voiceover).

   The script:
   1. Logs in to the Athena OS console.
   2. Navigates to the challenge page and triggers the live demo (window.cvPlayDemo).
   3. Records the browser as video using Playwright's recordVideo context option.
   4. Burns SRT captions into the final MP4 using ffmpeg.

   Prerequisites:
     - Athena OS console running locally (python manage.py runserver)
     - Playwright installed
     - ffmpeg on PATH

   Usage:
     node web/scripts/capture_challenge_walkthrough.mjs \
       --base-url http://127.0.0.1:8000 \
       --out artifacts/walkthrough \
       [--user probe] [--password probe]
     [--browser webkit|chromium|firefox]   (default: webkit = Safari engine)
*/
import fs from "node:fs";
import path from "node:path";
import { execSync } from "node:child_process";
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
const BASE = args.baseUrl || "http://127.0.0.1:8000";
const OUT = path.resolve(args.out || "artifacts/walkthrough");
const USER = args.user || "probe";
const PASSWORD = args.password || "probe";
const BROWSER = (args.browser || "webkit").toLowerCase(); // webkit = Safari engine
fs.mkdirSync(OUT, { recursive: true });

const WIDTH = 1920;
const HEIGHT = 1080;

// SRT caption beats matching the live demo timeline.
// The human-paced demo is longer than the old scripted version.
const CAPTION_BEATS = [
  { start: 0, end: 5, text: "Athena OS Challenge 02: Safer Urban Mobility — detect unsafe vehicle behaviour and deliver location-specific alerts." },
  { start: 5, end: 18, text: "Step 1 — Detect: Selecting issue types and entering the site location, baseline speed, and approach zones to monitor." },
  { start: 18, end: 24, text: "The isometric scene lights up — stalled vehicle pulses amber, queue builds on the north approach." },
  { start: 24, end: 38, text: "Step 2 — Verify: Selecting evidence types and entering detection threshold, queue trigger, and supporting evidence." },
  { start: 38, end: 52, text: "Step 3 — Guard: Selecting false-alarm guards and entering stale-data timeout, cycle comparison, and exclusions." },
  { start: 52, end: 68, text: "Step 4 — Coordinate: Selecting response actions and entering urgency levels, response owner, and diversion plan." },
  { start: 68, end: 85, text: "Generating the interactive HUD — live camera feed, real-time speed gauge, queue indicator, and alert log." },
  { start: 85, end: 93, text: "Cycling through Monitor, Detect, and Coordinate to show the HUD responding to simulated live traffic data." },
];

// Estimated total demo duration (sum of caption beats + buffer)
const DEMO_TOTAL_MS = 90000; // ~90 seconds for the human-paced typing demo

function formatSrt(ms) {
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const millis = ms % 1000;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(millis).padStart(3, "0")}`;
}

function writeSrt(beats, srtPath) {
  const lines = [];
  beats.forEach((b, i) => {
    lines.push(String(i + 1));
    lines.push(`${formatSrt(b.start * 1000)} --> ${formatSrt(b.end * 1000)}`);
    lines.push(b.text);
    lines.push("");
  });
  fs.writeFileSync(srtPath, lines.join("\n"), "utf-8");
}

// Build the final video: browser recording + SRT captions (no audio).
function buildFinalVideo(browserVideo, srtPath, outputVideo) {
  const style = "FontName=Helvetica Neue,FontSize=18,PrimaryColour=&H00FFFFFF,BackColour=&HC011161C,BorderStyle=4,Outline=0,Shadow=0,MarginV=36,Alignment=2";
  const escapedSrt = srtPath.replace(/'/g, "\\'");
  const vf = `scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,subtitles='${escapedSrt}':force_style='${style}'`;

  execSync(
    `ffmpeg -y -i "${browserVideo}" ` +
    `-vf "${vf}" ` +
    `-c:v libx264 -pix_fmt yuv420p ` +
    `-movflags +faststart "${outputVideo}"`,
    { stdio: "inherit" }
  );

  console.log(`Final video written to ${outputVideo}`);
}

// Write SRT captions
const srtPath = path.join(OUT, "vehicle_mobility_walkthrough.srt");
writeSrt(CAPTION_BEATS, srtPath);
console.log(`SRT written to ${srtPath}`);

// Launch browser and record the live demo
const launcher = pw[BROWSER];
if (!launcher) {
  console.error(`Unknown browser "${BROWSER}". Use webkit, chromium, or firefox.`);
  process.exit(2);
}
console.log(`Launching ${BROWSER} (headless)…`);
const browser = await launcher.launch({ headless: true });
let browserVideoPath = null;

try {
  const ctx = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT },
    reducedMotion: "reduce",
    deviceScaleFactor: 1,
    recordVideo: {
      dir: OUT,
      size: { width: WIDTH, height: HEIGHT },
    },
  });

  const page = await ctx.newPage();

  // Login
  console.log(`Logging in as ${USER} at ${BASE}...`);
  await page.goto(BASE + "/login/");
  await page.fill("#id_username", USER);
  await page.fill("#id_password", PASSWORD);
  await Promise.all([
    page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15000 }),
    page.click('[data-testid="signin-submit-button"]'),
  ]);
  console.log("Login successful.");

  // Navigate to challenge page
  await page.goto(`${BASE}/challenges/vehicles`);
  await page.waitForTimeout(1500);

  // Trigger the live demo
  console.log("Starting live demo...");
  await page.evaluate(() => window.cvPlayDemo());

  // Wait for the demo to complete
  console.log(`Waiting ${DEMO_TOTAL_MS}ms for demo to complete...`);
  await page.waitForTimeout(DEMO_TOTAL_MS);

  // Close the context to finalize the video file
  await ctx.close();
  console.log("Browser context closed, video finalized.");

  // Find the recorded video file (Playwright saves as webm in the OUT dir)
  const videoFiles = fs.readdirSync(OUT)
    .filter((f) => f.endsWith(".webm"))
    .map((f) => ({ f, mtime: fs.statSync(path.join(OUT, f)).mtimeMs }))
    .sort((a, b) => b.mtime - a.mtime);

  if (videoFiles.length === 0) {
    throw new Error("No webm video file found in output directory");
  }

  browserVideoPath = path.join(OUT, videoFiles[0].f);
  console.log(`Browser video recorded: ${browserVideoPath}`);

} catch (err) {
  console.error("Browser capture failed:", err.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}

// Build the final video with captions
const outputVideo = path.join(OUT, "vehicle_mobility_walkthrough.mp4");
if (browserVideoPath) {
  try {
    buildFinalVideo(browserVideoPath, srtPath, outputVideo);
    console.log("\n=== Walkthrough video complete ===");
    console.log(`Video: ${outputVideo}`);
    console.log(`SRT:   ${srtPath}`);
  } catch (e) {
    console.error("Final video build failed:", e.message);
    process.exitCode = 1;
  }
} else {
  console.log("No browser video captured. SRT is available at", srtPath);
}
