// Retakes docs/screenshot.png (the README image): builds the site, serves it, and shoots the home page
// in headless Chromium. Run with `npm run screenshot` after adding a project or post, or changing visuals.
// Set CHROMIUM=/path/to/chrome if it is not at /usr/bin/chromium.
import { spawn, spawnSync } from 'node:child_process';
import { chromium } from 'playwright-core';

const PORT = 4399;
const url = `http://localhost:${PORT}/`;

const build = spawnSync('npx', ['astro', 'build'], { stdio: 'inherit' });
if (build.status !== 0) process.exit(build.status ?? 1);

const server = spawn('npx', ['astro', 'preview', '--port', String(PORT)], { stdio: 'ignore', detached: true });
const stop = () => { try { process.kill(-server.pid); } catch {} };
process.on('exit', stop);

for (let i = 0; i < 50; i++) {
  try { if ((await fetch(url)).ok) break; } catch {}
  await new Promise((r) => setTimeout(r, 200));
}

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM ?? '/usr/bin/chromium', args: ['--no-sandbox'] });
const page = await browser.newPage({ viewport: { width: 1000, height: 780 }, deviceScaleFactor: 1.5 });
await page.goto(url, { waitUntil: 'networkidle' });
await page.mouse.move(2, 2); // no hover colour in the shot
await page.waitForTimeout(500);
await page.screenshot({ path: 'docs/screenshot.png' });
await browser.close();
stop();
console.log('wrote docs/screenshot.png');
