#!/usr/bin/env node
'use strict';

/**
 * Real Browser E2E Smoke Test for Homebase using Playwright + Microsoft Edge.
 * Spawns an isolated temp FastAPI server on a free port with a temp HOMEBASE_DATA_DIR
 * so real user data and scheduled tasks are never touched.
 */

const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn } = require('node:child_process');

const REPO_ROOT = path.resolve(__dirname, '..');
const BACKEND_DIR = path.join(REPO_ROOT, 'backend');
const DEFAULT_FAIL_DIR = path.join(
  REPO_ROOT,
  'local',
  'active',
  'reliability-verification-2026-12-13',
  'output',
  'e2e-last-failure'
);

function parseArgs(argv) {
  const opts = { browser: 'msedge', url: '', out: '' };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help') return { help: true };
    if (arg === '--url' && argv[i + 1]) opts.url = argv[++i];
    else if (arg === '--out' && argv[i + 1]) opts.out = path.resolve(argv[++i]);
    else if (arg === '--browser' && argv[i + 1]) opts.browser = argv[++i];
    else throw new Error(`Unknown or incomplete argument: ${arg}`);
  }
  return opts;
}

function loadPlaywright() {
  const candidates = [];
  if (process.env.PLAYWRIGHT_MODULE_PATH) {
    candidates.push(path.resolve(process.env.PLAYWRIGHT_MODULE_PATH));
  }
  for (const dir of [REPO_ROOT, __dirname]) {
    for (const pkg of ['playwright', '@playwright/test']) {
      try {
        candidates.push(require.resolve(pkg, { paths: [dir] }));
      } catch {}
    }
  }
  const caches = [
    process.env.npm_config_cache,
    process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'npm-cache'),
    path.join(os.homedir(), '.npm'),
  ].filter(Boolean);
  for (const cache of new Set(caches)) {
    const npxDir = path.join(cache, '_npx');
    if (!fs.existsSync(npxDir)) continue;
    const entries = fs
      .readdirSync(npxDir, { withFileTypes: true })
      .filter((d) => d.isDirectory())
      .sort(
        (a, b) =>
          fs.statSync(path.join(npxDir, b.name)).mtimeMs -
          fs.statSync(path.join(npxDir, a.name)).mtimeMs
      );
    for (const entry of entries) {
      candidates.push(path.join(npxDir, entry.name, 'node_modules', 'playwright'));
    }
  }
  for (const candidate of new Set(candidates)) {
    try {
      const api = require(candidate);
      if (api && api.chromium) {
        return { api, modulePath: require.resolve(candidate) };
      }
    } catch {}
  }
  throw new Error(
    'Playwright was not found in node_modules or npm _npx cache. Set PLAYWRIGHT_MODULE_PATH.'
  );
}

function findEdgeExecutable() {
  if (process.platform !== 'win32') return null;
  const bases = [
    process.env['PROGRAMFILES(X86)'],
    process.env.PROGRAMFILES,
    process.env.LOCALAPPDATA,
  ].filter(Boolean);
  for (const base of bases) {
    const cand = path.join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe');
    if (fs.existsSync(cand)) return cand;
  }
  return null;
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      srv.close(() => resolve(addr.port));
    });
  });
}

function fetchJson(url) {
  return new Promise((resolve, reject) => {
    const req = http.get(url, { timeout: 2000 }, (res) => {
      let data = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => (data += chunk));
      res.on('end', () => {
        if (res.statusCode !== 200) {
          return reject(new Error(`HTTP ${res.statusCode}`));
        }
        try {
          resolve(JSON.parse(data));
        } catch (err) {
          reject(err);
        }
      });
    });
    req.on('error', reject);
    req.on('timeout', () => {
      req.destroy(new Error('Request timeout'));
    });
  });
}

async function startTempServer() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'homebase-e2e-'));
  const dataDir = path.join(tmpRoot, 'HomebaseData');
  fs.mkdirSync(dataDir, { recursive: true });
  const realHomebaseData = path.resolve(os.homedir(), 'HomebaseData');
  if (path.resolve(dataDir).toLowerCase() === realHomebaseData.toLowerCase()) {
    throw new Error('Safety abort: temp dataDir resolves to real HomebaseData');
  }

  const pyCand = path.join(BACKEND_DIR, '.venv', 'Scripts', 'python.exe');
  const pythonBin = fs.existsSync(pyCand) ? pyCand : 'python';
  const port = await getFreePort();
  const baseUrl = `http://127.0.0.1:${port}`;
  const serverLog = [];

  const proc = spawn(
    pythonBin,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: BACKEND_DIR,
      env: {
        ...process.env,
        HOMEBASE_DATA_DIR: dataDir,
        HOMEBASE_PORT: String(port),
      },
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    }
  );
  proc.stdout.on('data', (d) => serverLog.push(d.toString('utf8')));
  proc.stderr.on('data', (d) => serverLog.push(d.toString('utf8')));

  const deadline = Date.now() + 20000;
  let health = null;
  while (Date.now() < deadline) {
    if (proc.exitCode !== null) {
      throw new Error(
        `uvicorn exited early (${proc.exitCode}): ${serverLog.join('').slice(-500)}`
      );
    }
    try {
      health = await fetchJson(`${baseUrl}/api/health`);
      if (health && health.status === 'ok') break;
    } catch {}
    await new Promise((r) => setTimeout(r, 200));
  }
  if (!health || health.status !== 'ok') {
    proc.kill();
    throw new Error('Timed out waiting for temp Homebase backend');
  }
  if (path.resolve(health.dataRoot).toLowerCase() !== path.resolve(dataDir).toLowerCase()) {
    proc.kill();
    throw new Error(`Hard-guard failed: dataRoot=${health.dataRoot} != ${dataDir}`);
  }

  return {
    baseUrl,
    dataDir,
    port,
    cleanup: async () => {
      if (proc.exitCode === null) {
        if (process.platform === 'win32' && proc.pid) {
          spawn('taskkill', ['/F', '/T', '/PID', String(proc.pid)], {
            stdio: 'ignore',
            windowsHide: true,
          });
        } else {
          proc.kill();
        }
        await new Promise((resolve) => {
          const t = setTimeout(resolve, 4000);
          proc.once('exit', () => {
            clearTimeout(t);
            resolve();
          });
        });
      }
      await new Promise((r) => setTimeout(r, 150));
      try {
        fs.rmSync(tmpRoot, { recursive: true, force: true, maxRetries: 6, retryDelay: 120 });
      } catch {}
    },
  };
}

function assert(cond, message) {
  if (!cond) throw new Error(message);
}

async function runFlows(page, baseUrl) {
  const flows = [];
  const step = async (name, fn) => {
    const t0 = Date.now();
    await fn();
    const ms = Date.now() - t0;
    flows.push({ name, status: 'pass', ms });
    console.log(`[PASS] ${name} (${ms}ms)`);
  };

  // F1: Boot & Shell
  await step('F1: Boot & Shell', async () => {
    await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
    await page.locator('.project-rail').getByText('Homebase').waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /\+ สร้างโปรเจค/ }).waitFor({ state: 'visible' });
    for (const tabLabel of ['Insights', 'Notes', 'Meetings', 'Knowledge']) {
      await page.locator('.v5-tabs-nav').getByRole('button', { name: tabLabel }).waitFor({ state: 'visible' });
    }
  });

  const projInitial = 'Alpha E2E';
  const projRenamed = 'Alpha Renamed';
  const folderOne = 'C:\\dev\\e2e-one';
  const folderTwo = 'C:\\dev\\e2e-two';

  // F2: Create Multi-Folder Project + Edit in Settings + Reload
  await step('F2: Multi-folder Project + Settings Edit + Reload', async () => {
    await page.getByRole('button', { name: /\+ สร้างโปรเจค/ }).click();
    const dialog = page.getByRole('dialog');
    await dialog.waitFor({ state: 'visible' });
    await dialog.getByLabel('ชื่อโปรเจค').fill(projInitial);
    const folderInput = dialog.getByPlaceholder(/C:\\dev\\my-project/);
    await folderInput.fill(folderOne);
    await dialog.getByRole('button', { name: /เพิ่มโฟลเดอร์/ }).click();
    await folderInput.fill(folderTwo);
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/projects') && res.request().method() === 'POST'
      ),
      dialog.getByRole('button', { name: 'สร้างโปรเจค' }).click(),
    ]);
    await dialog.waitFor({ state: 'hidden' });

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: projInitial }).waitFor({ state: 'visible' });

    await page.locator('.project-rail').getByRole('button', { name: 'ตั้งค่า' }).click();
    await page.getByRole('tab', { name: 'ที่เก็บและโน้ต' }).click();
    const settingsView = page.locator('.settings-view');
    await settingsView.getByText('ทั้งหมด 2 โปรเจค · เชื่อมโฟลเดอร์ทั้งหมด 2 โฟลเดอร์').waitFor({ state: 'visible' });
    await settingsView.getByText('2 โฟลเดอร์ · 0 โน้ต').waitFor({ state: 'visible' });

    await settingsView.getByRole('button', { name: `แก้ไขโปรเจค ${projInitial}` }).click();
    const editDialog = page.getByRole('dialog');
    await editDialog.getByRole('button', { name: `ลบโฟลเดอร์ ${folderOne}` }).click();
    await editDialog.getByLabel('ชื่อโปรเจค').fill(projRenamed);
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/projects/') && res.request().method() === 'PATCH'
      ),
      editDialog.getByRole('button', { name: 'บันทึกการแก้ไข' }).click(),
    ]);
    await editDialog.waitFor({ state: 'hidden' });

    await settingsView.getByText('ทั้งหมด 2 โปรเจค · เชื่อมโฟลเดอร์ทั้งหมด 1 โฟลเดอร์').waitFor({ state: 'visible' });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: projRenamed }).waitFor({ state: 'visible' });
  });

  // F3: Notes & Scratches Scope Isolation
  const uniqueSearchToken = 'นครศรีธรรมราช';
  await step('F3: Notes & Scratches Scope Isolation', async () => {
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: projRenamed }).click();
    await page.locator('.v5-tabs-nav').getByRole('button', { name: 'Notes' }).click();

    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/notes') && res.request().method() === 'POST'
      ),
      page.getByRole('button', { name: 'โน้ตใหม่', exact: true }).click(),
    ]);

    const editor = page.locator('.cm-content');
    await editor.waitFor({ state: 'visible' });
    await editor.click();
    await page.keyboard.type(`# งานโปรเจค\nตรวจสอบข้อมูล ${uniqueSearchToken}`, { delay: 5 });
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/notes/write') && res.request().method() === 'POST'
      ),
      page.keyboard.press('Control+s'),
    ]);

    // Create persisted scratch inside this project
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().endsWith('/api/scratches') && res.request().method() === 'POST'
      ),
      page.getByRole('button', { name: 'ร่างใหม่', exact: true }).click(),
    ]);
    await page.getByRole('tab', { name: 'ร่าง (1)' }).waitFor({ state: 'visible' });

    // Switch to ภาพรวม (Overview) and confirm neither project note nor scratch leaks
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: 'ภาพรวม' }).click();
    await page.locator('.v5-tabs-nav').getByRole('button', { name: 'Notes' }).click();
    await page.getByRole('tab', { name: 'โน้ตจริง (0)' }).waitFor({ state: 'visible' });
    await page.getByRole('tab', { name: 'ร่าง (0)' }).waitFor({ state: 'visible' });

    // Switch back to project and reload -> counts persist
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: projRenamed }).click();
    await page.locator('.v5-tabs-nav').getByRole('button', { name: 'Notes' }).click();
    await page.getByRole('tab', { name: 'โน้ตจริง (1)' }).waitFor({ state: 'visible' });
    await page.getByRole('tab', { name: 'ร่าง (1)' }).waitFor({ state: 'visible' });
  });

  // F4: Insights & Sticky Board Persistence
  await step('F4: Insights & Sticky Board Persistence', async () => {
    await page.locator('.v5-tabs-nav').getByRole('button', { name: 'Insights' }).click();
    await page.getByText('กระดานแผ่นแปะ').waitFor({ state: 'visible' });
    const cardText = 'E2E Sticky Task Check';
    await page.getByPlaceholder('แปะเรื่องที่ต้องทำต่อหรือไอเดียกันลืม…').fill(cardText);
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/board') && res.request().method() === 'PUT'
      ),
      page.getByRole('button', { name: /แปะการ์ด/ }).click(),
    ]);
    await page.getByText(cardText).waitFor({ state: 'visible' });

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('.project-rail .rail-nav-btn').filter({ hasText: projRenamed }).click();
    await page.locator('.v5-tabs-nav').getByRole('button', { name: 'Insights' }).click();
    await page.getByText(cardText).waitFor({ state: 'visible' });
  });

  // F5: Settings Daily Schedule UI (non-destructive, does not register Windows Task)
  await step('F5: Settings Daily Schedule UI', async () => {
    await page.locator('.project-rail').getByRole('button', { name: 'ตั้งค่า' }).click();
    await Promise.all([
      page.waitForResponse((res) => res.url().includes('/api/nightly/status')),
      page.getByRole('tab', { name: 'อัปเดตอัตโนมัติ' }).click(),
    ]);

    const timeVal = await page.getByLabel('เวลาที่รันอัตโนมัติ').inputValue();
    assert(timeVal === '05:00', `Expected default schedule time 05:00, got ${timeVal}`);
    await page.getByText('สถานะรอบล่าสุดและการซ่อม').waitFor({ state: 'visible' });
    await page.getByText(/Task Scheduler:/).waitFor({ state: 'visible' });
  });

  // F6: Quick Search (Ctrl+K) & Modal Escape
  await step('F6: Quick Search Ctrl+K & Escape', async () => {
    await page.keyboard.press('Control+k');
    const searchInput = page.getByPlaceholder(/ค้นหาชื่อโน้ตหรือเนื้อหา/);
    await searchInput.waitFor({ state: 'visible' });
    await Promise.all([
      page.waitForResponse(
        (res) => res.url().includes('/api/search') && res.request().method() === 'GET'
      ),
      searchInput.fill(uniqueSearchToken),
    ]);
    await page.locator('.search-hit').first().waitFor({ state: 'visible' });
    await page.keyboard.press('Escape');
    await searchInput.waitFor({ state: 'hidden' });
  });

  return flows;
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    console.log('Usage: node scripts/e2e_smoke.cjs [--url <http://127.0.0.1:port>] [--out <dir>] [--browser msedge|chromium]');
    return 0;
  }

  const { api, modulePath } = loadPlaywright();
  const launch = { headless: true, timeout: 15000 };
  if (opts.browser === 'msedge') {
    const edgeExe = findEdgeExecutable();
    if (edgeExe) launch.executablePath = edgeExe;
  }
  if (!launch.executablePath && !fs.existsSync(api.chromium.executablePath())) {
    const fallbackEdge = findEdgeExecutable();
    if (fallbackEdge) launch.executablePath = fallbackEdge;
  }

  let server = null;
  let browser = null;
  const pageErrors = [];
  const consoleErrors = [];
  const httpFailures = [];
  let flows = [];
  let failed = false;
  let failureMessage = '';
  let failureShotPath = '';

  try {
    let targetUrl = opts.url;
    if (!targetUrl) {
      server = await startTempServer();
      targetUrl = server.baseUrl;
    }

    browser = await api.chromium.launch(launch);
    const context = await browser.newContext({ viewport: { width: 1280, height: 840 } });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.setDefaultNavigationTimeout(20000);

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('requestfailed', (req) => {
      httpFailures.push({ url: req.url(), failure: req.failure()?.errorText || 'requestfailed' });
    });
    page.on('response', (res) => {
      if (res.status() >= 400) {
        httpFailures.push({ url: res.url(), status: res.status() });
      }
    });

    try {
      flows = await runFlows(page, targetUrl);
    } catch (err) {
      failed = true;
      failureMessage = err && err.message ? err.message : String(err);
      const outDir = opts.out || DEFAULT_FAIL_DIR;
      fs.mkdirSync(outDir, { recursive: true });
      failureShotPath = path.join(outDir, 'e2e-failure.png');
      try {
        await page.screenshot({ path: failureShotPath, animations: 'disabled' });
      } catch {}
    }

    if (pageErrors.length > 0 || consoleErrors.length > 0 || httpFailures.length > 0) {
      failed = true;
      if (!failureMessage) {
        failureMessage = `Runtime errors detected (pageErrors=${pageErrors.length}, consoleErrors=${consoleErrors.length}, httpFailures=${httpFailures.length})`;
      }
      if (!failureShotPath) {
        const outDir = opts.out || DEFAULT_FAIL_DIR;
        fs.mkdirSync(outDir, { recursive: true });
        failureShotPath = path.join(outDir, 'e2e-runtime-error.png');
        try {
          await page.screenshot({ path: failureShotPath, animations: 'disabled' });
        } catch {}
      }
    }

    await context.close();
  } finally {
    if (browser) await browser.close();
    if (server) await server.cleanup();
  }

  const report = {
    modulePath,
    browser: launch.executablePath || 'playwright-chromium',
    flows,
    pageErrors,
    consoleErrors,
    httpFailures,
    failed,
    failureMessage,
    failureShotPath,
  };

  if (opts.out || failed) {
    const outDir = opts.out || DEFAULT_FAIL_DIR;
    fs.mkdirSync(outDir, { recursive: true });
    fs.writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(report, null, 2) + '\n');
  }

  if (failed) {
    console.error(`[FAIL] E2E Smoke failed: ${failureMessage}`);
    if (pageErrors.length) console.error('  pageErrors:', pageErrors);
    if (consoleErrors.length) console.error('  consoleErrors:', consoleErrors);
    if (httpFailures.length) console.error('  httpFailures:', httpFailures);
    if (failureShotPath) console.error(`  screenshot: ${failureShotPath}`);
    return 1;
  }

  console.log(`E2E summary: ${flows.length}/6 flows passed, 0 console/page/HTTP errors`);
  return 0;
}

main()
  .then((code) => {
    process.exitCode = code;
  })
  .catch((err) => {
    console.error('[FAIL] E2E Smoke crashed:', err);
    process.exitCode = 1;
  });
