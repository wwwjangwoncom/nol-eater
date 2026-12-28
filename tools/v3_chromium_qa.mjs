#!/usr/bin/env node
/**
 * NOL-EATER v3 Overnight Studio — Real Headless Chromium CDP Verification Harness
 * Zero external npm dependencies (uses Node 24 native http + WebSocket + installed Chrome).
 */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), '..');
const DOCS_ROOT = path.join(REPO_ROOT, 'docs');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.mp4': 'video/mp4',
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.ico': 'image/x-icon',
};

export function findChrome() {
  const candidates = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error('No Chrome/Edge executable found');
}

export function startStaticServer(rootDir = DOCS_ROOT) {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0];
      if (urlPath === '/favicon.ico') { res.writeHead(204); res.end(); return; }
      let rel = decodeURIComponent(urlPath).replace(/^\/+/, '');
      if (!rel || rel.endsWith('/')) rel += 'index.html';
      const full = path.resolve(rootDir, rel);
      if (!full.startsWith(path.resolve(rootDir))) {
        res.writeHead(403);
        res.end('Forbidden');
        return;
      }
      if (!fs.existsSync(full) || fs.statSync(full).isDirectory()) {
        const idx = path.join(full, 'index.html');
        if (fs.existsSync(idx)) {
          res.writeHead(200, { 'Content-Type': MIME['.html'] });
          fs.createReadStream(idx).pipe(res);
          return;
        }
        res.writeHead(404);
        res.end('Not Found: ' + rel);
        return;
      }
      const ext = path.extname(full).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(full).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${port}` });
    });
  });
}

async function fetchJson(url) {
  const res = await fetch(url);
  return res.json();
}

export async function launchChromium() {
  const chromePath = findChrome();
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'nol-v3-chrome-'));
  const port = 9300 + Math.floor(Math.random() * 600);
  const proc = spawn(chromePath, [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-background-networking',
    '--disable-sync',
    '--mute-audio',
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${userDataDir}`,
    'about:blank',
  ], { stdio: 'ignore' });

  let wsUrl = null;
  for (let i = 0; i < 60; i++) {
    try {
      const targets = await fetchJson(`http://127.0.0.1:${port}/json/list`);
      const page = targets.find((t) => t.type === 'page' && t.webSocketDebuggerUrl);
      if (page) {
        wsUrl = page.webSocketDebuggerUrl;
        break;
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 150));
  }
  if (!wsUrl) {
    proc.kill();
    throw new Error('Failed to connect to headless Chromium CDP');
  }

  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const listeners = new Map();

  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(String(ev.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
      else resolve(msg.result);
    } else if (msg.method && listeners.has(msg.method)) {
      for (const fn of listeners.get(msg.method)) fn(msg.params);
    }
  });

  function send(method, params = {}) {
    const id = nextId++;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }

  function on(method, fn) {
    if (!listeners.has(method)) listeners.set(method, []);
    listeners.get(method).push(fn);
  }

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Network.enable');

  async function close() {
    try { ws.close(); } catch {}
    try { proc.kill(); } catch {}
    await new Promise((r) => setTimeout(r, 250));
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
  }

  return { send, on, close };
}

export async function verifyPage(cdp, baseUrl, route, opts = {}) {
  const width = opts.width || 1440;
  const height = opts.height || 900;
  const consoleErrors = [];
  const externalRequests = [];
  const failedRequests = [];

  const onConsole = (p) => {
    if (p.type === 'error') {
      consoleErrors.push((p.args || []).map((a) => a.value ?? a.description ?? '').join(' '));
    }
  };
  const onException = (p) => {
    consoleErrors.push(p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || 'Uncaught exception');
  };
  const onReq = (p) => {
    const u = p.request?.url || '';
    if (u && !u.startsWith(baseUrl) && !u.startsWith('data:') && !u.startsWith('blob:') && u !== 'about:blank') {
      externalRequests.push(u);
    }
  };
  const onResp = (p) => {
    const u = p.response?.url || '';
    const status = p.response?.status || 0;
    if (u.startsWith(baseUrl) && status >= 400) {
      failedRequests.push(`${status} ${u}`);
    }
  };

  cdp.on('Runtime.consoleAPICalled', onConsole);
  cdp.on('Runtime.exceptionThrown', onException);
  cdp.on('Network.requestWillBeSent', onReq);
  cdp.on('Network.responseReceived', onResp);

  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: width <= 500,
  });

  const url = `${baseUrl}/${route.replace(/^\/+/, '')}`;
  await cdp.send('Page.navigate', { url });
  await new Promise((r) => setTimeout(r, opts.waitMs || 700));

  let customResult = null;
  if (opts.evalScript) {
    const r = await cdp.send('Runtime.evaluate', {
      expression: opts.evalScript,
      awaitPromise: true,
      returnByValue: true,
    });
    customResult = r?.result?.value;
    await new Promise((r) => setTimeout(r, 250));
  }

  const auditExpr = `(() => {
    const html = document.documentElement;
    const body = document.body;
    const overflowX = Math.max(0, Math.round(html.scrollWidth - window.innerWidth));
    const brokenGlyphs = (body.innerText || '').includes('\\uFFFD');
    const cspMeta = document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.getAttribute('content') || '';
    const imgs = [...document.querySelectorAll('img')];
    const brokenImgs = imgs.filter(i => !i.complete || i.naturalWidth === 0).map(i => i.getAttribute('src'));
    // Check visible header/nav/button collisions
    const navItems = [...document.querySelectorAll('header a, header button')].filter(el => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    });
    let collisions = 0;
    for (let i = 0; i < navItems.length; i++) {
      const a = navItems[i].getBoundingClientRect();
      for (let j = i + 1; j < navItems.length; j++) {
        const b = navItems[j].getBoundingClientRect();
        const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ox > 2 && oy > 2) collisions++;
      }
    }
    const h1 = document.querySelector('h1')?.textContent?.trim() || '';
    const title = document.title;
    const lang = html.lang || '';
    const buttonsWithoutLabel = [...document.querySelectorAll('button')].filter(b => {
      const t = (b.textContent || '').trim();
      const al = b.getAttribute('aria-label') || b.getAttribute('title') || '';
      return !t && !al;
    }).length;
    return {
      title, h1, lang, overflowX, brokenGlyphs, hasCsp: cspMeta.includes("default-src 'none'"),
      brokenImgs, collisions, buttonsWithoutLabel, textLen: (body.innerText || '').trim().length
    };
  })()`;

  const auditRes = await cdp.send('Runtime.evaluate', {
    expression: auditExpr,
    returnByValue: true,
  });
  const audit = auditRes?.result?.value || {};

  if (opts.screenshotPath) {
    fs.mkdirSync(path.dirname(opts.screenshotPath), { recursive: true });
    const shot = await cdp.send('Page.captureScreenshot', {
      format: 'png',
      fromSurface: true,
      captureBeyondViewport: !!opts.fullPage,
    });
    fs.writeFileSync(opts.screenshotPath, Buffer.from(shot.data, 'base64'));
  }

  const pass =
    consoleErrors.length === 0 &&
    externalRequests.length === 0 &&
    failedRequests.length === 0 &&
    audit.overflowX <= 1 &&
    !audit.brokenGlyphs &&
    (audit.brokenImgs || []).length === 0 &&
    audit.collisions === 0 &&
    audit.hasCsp &&
    audit.textLen > 40;

  return {
    route,
    viewport: `${width}x${height}`,
    pass,
    consoleErrors,
    externalRequests,
    failedRequests,
    audit,
    customResult,
  };
}

// CLI entrypoint
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename)) {
  const args = process.argv.slice(2);
  const routes = args.length ? args : ['index.html'];
  const { server, baseUrl } = await startStaticServer(DOCS_ROOT);
  const cdp = await launchChromium();
  const results = [];
  try {
    for (const r of routes) {
      const res = await verifyPage(cdp, baseUrl, r, { width: 1440, height: 900 });
      results.push(res);
    }
  } finally {
    await cdp.close();
    server.close();
  }
  console.log(JSON.stringify(results, null, 2));
  const allPass = results.every((r) => r.pass);
  process.exit(allPass ? 0 : 1);
}
