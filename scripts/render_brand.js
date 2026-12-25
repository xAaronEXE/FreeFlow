'use strict';

/*
 * Render the committed brand SVG sources to PNG exports with Electron (offscreen).
 *
 * Run through build-brand.cmd, or directly from the repo root:
 *   desktop\node_modules\.bin\electron.cmd scripts\render_brand.js
 *
 * Outputs:
 *   brand/icons/icon-<size>.png (16, 20, 24, 32, 40, 48, 64, 128, 256, 512, 1024)
 *   brand/github/avatar-1024.png, avatar-512.png
 *   brand/github/social-preview-1280x640.png
 *   brand/readme/readme-banner-1280x420.png
 *   brand/brand-sheet.png
 */

const { app, BrowserWindow } = require('electron');
const fs = require('node:fs');
const path = require('node:path');

app.commandLine.appendSwitch('force-device-scale-factor', '1');
// Closing the last offscreen window must not quit before all jobs finish.
app.on('window-all-closed', () => {});

const ROOT = path.resolve(__dirname, '..');
const MARK = 'brand/logo/freeflow-mark.svg';
const AVATAR = 'brand/logo/freeflow-avatar.svg';

const jobs = [
  ...[16, 20, 24, 32, 40, 48, 64, 128, 256, 512, 1024].map((size) => ({
    input: MARK,
    width: size,
    height: size,
    output: `brand/icons/icon-${size}.png`,
  })),
  { input: AVATAR, width: 1024, height: 1024, output: 'brand/github/avatar-1024.png' },
  { input: AVATAR, width: 512, height: 512, output: 'brand/github/avatar-512.png' },
  { input: 'brand/github/social-preview-1280x640.svg', width: 1280, height: 640, output: 'brand/github/social-preview-1280x640.png' },
  { input: 'brand/readme/readme-banner-1280x420.svg', width: 1280, height: 420, output: 'brand/readme/readme-banner-1280x420.png' },
  { input: 'brand/brand-sheet.svg', width: 1600, height: 1000, output: 'brand/brand-sheet.png' },
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function renderJob(job) {
  const inputPath = path.join(ROOT, job.input);
  const outputPath = path.join(ROOT, job.output);
  if (!fs.existsSync(inputPath)) throw new Error(`Missing SVG source: ${inputPath}`);
  const win = new BrowserWindow({
    width: job.width,
    height: job.height,
    show: false,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    webPreferences: { offscreen: true, backgroundThrottling: false, sandbox: true },
  });
  try {
    await win.loadFile(inputPath);
    await sleep(300);
    const image = await win.webContents.capturePage({ x: 0, y: 0, width: job.width, height: job.height });
    const size = image.getSize();
    if (size.width !== job.width || size.height !== job.height) {
      throw new Error(`Unexpected size for ${job.output}: ${size.width}x${size.height}`);
    }
    fs.mkdirSync(path.dirname(outputPath), { recursive: true });
    fs.writeFileSync(outputPath, image.toPNG());
    console.log(`rendered ${job.output} (${size.width}x${size.height})`);
  } finally {
    win.destroy();
  }
}

app.whenReady().then(async () => {
  try {
    for (const job of jobs) await renderJob(job);
    console.log(`Rendered ${jobs.length} brand PNG files.`);
    app.exit(0);
  } catch (err) {
    console.error('Brand render failed:', err && err.message ? err.message : err);
    app.exit(1);
  }
}).catch((err) => {
  console.error('Brand render failed:', err && err.message ? err.message : err);
  app.exit(1);
});
