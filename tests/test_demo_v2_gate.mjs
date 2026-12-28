import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';

const root = process.cwd();
const demoDir = path.join(root, 'docs');
const shotsIdx = process.argv.indexOf('--shots-dir');
const shotsDir = shotsIdx >= 0 ? process.argv[shotsIdx + 1] : null;
if (shotsDir) fs.mkdirSync(shotsDir, { recursive: true });

const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha256 = b => crypto.createHash('sha256').update(b).digest('hex');
const mime = {
  '.html': 'text/html; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8'
};

const server = http.createServer((req, res) => {
  const urlPath = (req.url || '/').split('?')[0];
  const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
  if (!/^[a-zA-Z0-9_./-]+$/.test(rel) || rel.includes('..')) { res.writeHead(404); return res.end(); }
  const f = path.join(demoDir, rel);
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': mime[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  res.end(fs.readFileSync(f));
});

await new Promise(r => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}/`;
const chrome = process.env.NOL_CHROMIUM || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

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
  const clipped = labels.filter(l => l.left < stage.left - 0.5 || l.right > stage.right + 0.5 || l.top < stage.top - 0.5 || l.bottom > stage.bottom + 0.5).map(l => l.text);
  const footerRect = document.getElementById('metrics')?.getBoundingClientRect();
  const bottomClipped = footerRect ? (footerRect.bottom > window.innerHeight + 0.5) : false;
  return {
    state: window.demoState,
    labelCount: labels.length,
    collisionCount: collisions.length,
    collisions,
    clippedCount: clipped.length,
    clipped,
    bottomClipped,
    overflowX: document.documentElement.scrollWidth > window.innerWidth
  };
})()`;

async function verifyViewport(name, width, height, mobile) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), `nol-demo-v2-${name}-`));
  const proc = spawn(chrome, [
    '--headless=new', '--disable-background-networking', '--disable-sync', '--no-first-run',
    '--no-default-browser-check', '--disable-extensions', '--remote-debugging-port=0',
    `--window-size=${width},${height}`, '--user-data-dir=' + profile, 'about:blank'
  ], { windowsHide: true, stdio: 'ignore' });

  let ws, id = 0;
  const pending = new Map(), consoleErrors = [], ext = [];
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
    throw Error(`${name} timeout: ${expr}`);
  }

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
      if (r.method === 'Runtime.exceptionThrown') consoleErrors.push(r.params.exceptionDetails.text);
      if (r.method === 'Runtime.consoleAPICalled' && r.params.type === 'error') consoleErrors.push(JSON.stringify(r.params.args));
    };
    await call('Page.enable'); await call('Network.enable'); await call('Runtime.enable');
    await call('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
    await call('Page.navigate', { url: base + 'demo/index.html' });
    await waitFor('window.demoV2Ready === true');
    await sleep(300);

    // Check required cards, GitHub button, and absence of old toy 21x2=42
    const contentCheck = await evalJS(`(() => {
      const txt = document.body.innerText;
      const gh = document.querySelector('a.gh-star');
      return {
        hasSpeedCard: txt.includes('22.91s vs 0.40s (5,580% faster)'),
        hasLangBadge: txt.includes('4 languages (Python/JS/Rust/C++) 72/72 identical SHA'),
        hasJobsSummary: txt.includes('201 real jobs in 22.9ms'),
        ghHref: gh?.getAttribute('href'),
        ghText: gh?.innerText?.trim(),
        hasOldToy: txt.includes('Double × 2') || txt.includes('Add one + 1') || txt.includes('21×2')
      };
    })()`);
    assert.equal(contentCheck.hasSpeedCard, true, `${name}: missing 22.91s vs 0.40s card`);
    assert.equal(contentCheck.hasLangBadge, true, `${name}: missing 4 languages badge`);
    assert.equal(contentCheck.hasJobsSummary, true, `${name}: missing 201 real jobs summary`);
    assert.equal(contentCheck.ghHref, 'https://github.com/wwwjangwoncom/nol-eater', `${name}: GitHub href mismatch`);
    assert.equal(contentCheck.ghText, 'Star on GitHub', `${name}: GitHub text mismatch`);
    assert.equal(contentCheck.hasOldToy, false, `${name}: old toy example still present`);

    const views = [];
    const ov = await evalJS(measureExpr);
    assert.equal(ov.state.count, 135, `${name}: overview must show 135 nodes`);
    assert.equal(ov.state.domains, 38, `${name}: overview must show 38 domains`);
    assert.equal(ov.collisionCount, 0, `${name}: overview collisions: ${JSON.stringify(ov.collisions)}`);
    assert.equal(ov.clippedCount, 0, `${name}: overview clipped: ${JSON.stringify(ov.clipped)}`);
    assert.equal(ov.overflowX, false, `${name}: horizontal overflow on overview`);
    if (!mobile) assert.equal(ov.bottomClipped, false, `${name}: footer bottom clipped on desktop`);
    views.push({ view: 'overview', members: ov.state.count, labels: ov.labelCount, collisions: ov.collisionCount, clipped: ov.clippedCount });

    for (const [vName, btnId] of [['AI Models', 'btnModels'], ['Connect & Run', 'btnPlugin'], ['Agent Domain', 'btnAgent'], ['Resources', 'btnResources']]) {
      await evalJS(`document.getElementById(${JSON.stringify(btnId)}).click(); true`);
      await waitFor(`window.demoState?.animation_state === 'settled' && window.demoState?.mode !== 'constellations'`);
      await sleep(160);
      const res = await evalJS(measureExpr);
      assert.equal(res.collisionCount, 0, `${name} ${vName} collisions: ${JSON.stringify(res.collisions)}`);
      assert.equal(res.clippedCount, 0, `${name} ${vName} clipped: ${JSON.stringify(res.clipped)}`);
      assert.equal(res.overflowX, false, `${name} ${vName}: horizontal overflow`);
      views.push({ view: vName, members: res.state.count, labels: res.labelCount, collisions: res.collisionCount, clipped: res.clippedCount });
    }

    // Return to AI Models and click a real model node to verify SHA-256 + query time + runtime LLM 0 + capture screenshot
    await evalJS(`document.getElementById('btnModels').click(); true`);
    await waitFor(`window.demoState?.animation_state === 'settled' && window.demoState?.mode !== 'constellations'`);
    await sleep(160);
    await evalJS(`document.querySelector('.leaf-node[data-role="model"]')?.dispatchEvent(new MouseEvent('click', { bubbles: true })); true`);
    await sleep(120);

    const inspectCheck = await evalJS(`(() => ({
      feature: document.getElementById('feature').textContent,
      sha: document.getElementById('kpiSha').textContent.trim(),
      time: document.getElementById('kpiTime').textContent.trim(),
      llm: document.getElementById('kpiLlm').textContent.trim(),
      role: document.getElementById('kpiRole').textContent.trim()
    }))()`);
    assert.match(inspectCheck.sha, /^[a-f0-9]{64}$/, `${name}: node SHA-256 must be 64 hex chars, got ${inspectCheck.sha}`);
    assert.match(inspectCheck.time, /ms$/, `${name}: query time must end in ms`);
    assert.equal(inspectCheck.llm, '0', `${name}: runtime LLM must be 0`);

    const postClick = await evalJS(measureExpr);
    assert.equal(postClick.collisionCount, 0, `${name} post-click collisions: ${JSON.stringify(postClick.collisions)}`);
    assert.equal(postClick.clippedCount, 0, `${name} post-click clipped: ${JSON.stringify(postClick.clipped)}`);

    let shotInfo = null;
    if (shotsDir) {
      const shotFile = name === 'desktop' ? 'demo-v2-desktop-1920x1080.png' : 'demo-v2-mobile-390x844.png';
      const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: mobile });
      const buf = Buffer.from(shot.data, 'base64');
      fs.writeFileSync(path.join(shotsDir, shotFile), buf);
      shotInfo = { file: shotFile, size: buf.length, sha256: sha256(buf) };
    }

    assert.deepEqual(consoleErrors, [], `${name}: console errors: ${JSON.stringify(consoleErrors)}`);
    assert.deepEqual(ext, [], `${name}: external requests: ${JSON.stringify(ext)}`);

    return {
      viewport: { name, width, height, mobile },
      status: 'PASS',
      total_collisions: views.reduce((s, v) => s + v.collisions, 0) + postClick.collisionCount,
      total_clipped: views.reduce((s, v) => s + v.clipped, 0) + postClick.clippedCount,
      console_errors: consoleErrors.length,
      external_requests: ext.length,
      horizontal_overflow: false,
      node_click_proof: inspectCheck,
      screenshot: shotInfo,
      views
    };
  } finally {
    if (ws) ws.close();
    proc.kill();
    await sleep(300);
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
  }
}

try {
  const desktop = await verifyViewport('desktop', 1920, 1080, false);
  const mobile = await verifyViewport('mobile', 390, 844, true);
  console.log(JSON.stringify({ status: 'PASS', desktop, mobile }, null, 2));
} finally {
  server.close();
}
