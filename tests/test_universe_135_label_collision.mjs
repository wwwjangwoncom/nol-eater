import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';

const root = process.cwd();
const previewDir = path.join(root, 'src', 'universe', 'preview');
const width = 1920, height = 1080;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'nol-135-gate-'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const mime = { '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css', '.json': 'application/json; charset=utf-8' };

const publicManifestDir = path.join(root, 'docs', 'demo', 'data');
assert(fs.existsSync(path.join(publicManifestDir, 'model_manifest.json')), 'checked-in public model_manifest.json required');
assert(fs.existsSync(path.join(publicManifestDir, 'resource_manifest.json')), 'checked-in public resource_manifest.json required');

const server = http.createServer((req, res) => {
  const urlPath = (req.url || '/').split('?')[0];
  const file = urlPath === '/' ? 'preview.html' : urlPath.slice(1);
  if (!/^[a-zA-Z0-9_.-]+$/.test(file)) { res.writeHead(404); return res.end(); }
  const f = ['model_manifest.local.json','resource_manifest.local.json'].includes(file) ? path.join(publicManifestDir, file.replace('.local','')) : path.join(previewDir, file);
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': mime[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  res.end(fs.readFileSync(f));
});

await new Promise(r => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}/`;
const chrome = process.env.NOL_CHROMIUM || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const proc = spawn(chrome, [
  '--headless=new', '--disable-background-networking', '--disable-sync', '--no-first-run',
  '--no-default-browser-check', '--disable-extensions', '--remote-debugging-port=0',
  `--window-size=${width},${height}`, '--user-data-dir=' + profile, 'about:blank'
], { windowsHide: true, stdio: 'ignore' });

let ws, id = 0;
const pending = new Map(), exceptions = [], ext = [];
const call = (method, params = {}) => new Promise((resolve, reject) => {
  const n = ++id;
  pending.set(n, { resolve, reject });
  ws.send(JSON.stringify({ id: n, method, params }));
});
const evalJS = async expression => {
  const e = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (e.exceptionDetails) throw Error(JSON.stringify(e.exceptionDetails));
  return e.result.value;
};
async function waitFor(expr, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await evalJS(expr)) return;
    await sleep(40);
  }
  throw Error('timeout: ' + expr);
}

const measureExpr = `(() => {
  const stage = document.getElementById('graph').getBoundingClientRect();
  const labels = [...document.querySelectorAll('#graph text')].filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }).map(el => {
    const r = el.getBoundingClientRect();
    return { text: el.textContent, left: r.left, top: r.top, right: r.right, bottom: r.bottom };
  });
  const collisions = [];
  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++) {
      const a = labels[i], b = labels[j];
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 0 && oy > 0) collisions.push({ a: a.text, b: b.text, ox: +ox.toFixed(1), oy: +oy.toFixed(1) });
    }
  }
  const clipped = labels.filter(l => l.left < stage.left || l.right > stage.right || l.top < stage.top || l.bottom > stage.bottom).map(l => l.text);
  return { state: window.previewState, labelCount: labels.length, collisionCount: collisions.length, collisions, clippedCount: clipped.length, clipped };
})()`;

try {
  const dpath = path.join(profile, 'DevToolsActivePort');
  for (let i = 0; i < 100 && !fs.existsSync(dpath); i++) await sleep(100);
  const port = fs.readFileSync(dpath, 'utf8').split('\n')[0];
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.addEventListener('open', r, { once: true }); ws.addEventListener('error', j, { once: true }); });
  ws.onmessage = e => {
    const r = JSON.parse(e.data);
    if (r.id) { const x = pending.get(r.id); if (x) { pending.delete(r.id); r.error ? x.reject(Error(JSON.stringify(r.error))) : x.resolve(r.result); } }
    if (r.method === 'Network.requestWillBeSent' && !r.params.request.url.startsWith(base) && r.params.request.url !== 'about:blank') ext.push(r.params.request.url);
    if (r.method === 'Runtime.exceptionThrown') exceptions.push(r.params.exceptionDetails.text);
  };
  await call('Page.enable'); await call('Network.enable'); await call('Runtime.enable');
  await call('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
  await call('Page.navigate', { url: base + 'preview.html' });
  await waitFor('window.previewReady === true');
  await sleep(250);

  const checks = [];
  const ov = await evalJS(measureExpr);
  assert.equal(ov.state.count, 135, 'overview count must be 135');
  assert.equal(ov.state.overview_label_count, 38, 'overview domains must be 38');
  assert.equal(ov.collisionCount, 0, 'overview collisions must be 0');
  assert.equal(ov.clippedCount, 0, 'overview clipped must be 0');
  checks.push({ view: 'overview', members: ov.state.count, labels: ov.labelCount, collisions: ov.collisionCount, clipped: ov.clippedCount });

  for (const [name, btnId] of [['AI antigravity (modelZoom)', 'modelZoom'], ['Connect & Run (pluginZoom)', 'pluginZoom'], ['Inspect function (detailZoom)', 'detailZoom']]) {
    await evalJS(`document.getElementById(${JSON.stringify(btnId)}).click(); true`);
    await waitFor(`window.previewState?.animation_state === 'settled' && window.previewState?.mode !== 'constellations'`);
    await sleep(120);
    const res = await evalJS(measureExpr);
    assert.equal(res.collisionCount, 0, `${name} collisions must be 0: ${JSON.stringify(res.collisions)}`);
    assert.equal(res.clippedCount, 0, `${name} clipped must be 0: ${JSON.stringify(res.clipped)}`);
    checks.push({ view: name, members: res.state.count, labels: res.labelCount, collisions: res.collisionCount, clipped: res.clippedCount });
  }

  // Check all large domains (>=5 members)
  await evalJS(`document.getElementById('overview').click(); true`);
  await waitFor(`window.previewState?.animation_state === 'settled' && window.previewState?.mode === 'constellations'`);
  const domainIds = await evalJS(`[...document.querySelectorAll('.domain')].map(d => ({ id: d.dataset.domainId, title: d.querySelector('title')?.textContent, count: parseInt(d.querySelector('.number')?.textContent || '0', 10) }))`);
  for (const d of domainIds.filter(x => x.count >= 5)) {
    await evalJS(`document.querySelector('.domain[data-domain-id="${d.id}"]')?.dispatchEvent(new MouseEvent('click', { bubbles: true })); true`);
    await waitFor(`window.previewState?.animation_state === 'settled' && window.previewState?.mode !== 'constellations'`);
    await sleep(100);
    const res = await evalJS(measureExpr);
    assert.equal(res.collisionCount, 0, `${d.title} collisions must be 0: ${JSON.stringify(res.collisions)}`);
    assert.equal(res.clippedCount, 0, `${d.title} clipped must be 0: ${JSON.stringify(res.clipped)}`);
    checks.push({ view: `domain:${d.title}`, members: res.state.count, labels: res.labelCount, collisions: res.collisionCount, clipped: res.clippedCount });
    await evalJS(`document.getElementById('overview').click(); true`);
    await waitFor(`window.previewState?.animation_state === 'settled' && window.previewState?.mode === 'constellations'`);
  }

  assert.deepEqual(exceptions, [], 'zero JS exceptions');
  assert.deepEqual(ext, [], 'zero external requests');

  console.log(JSON.stringify({
    status: 'PASS',
    viewport: { width, height },
    total_views_checked: checks.length,
    total_collisions: checks.reduce((s, c) => s + c.collisions, 0),
    total_clipped: checks.reduce((s, c) => s + c.clipped, 0),
    js_exceptions: exceptions.length,
    external_requests: ext.length,
    checks
  }, null, 2));
} finally {
  if (ws) ws.close();
  proc.kill();
  server.close();
  await sleep(300);
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
}
