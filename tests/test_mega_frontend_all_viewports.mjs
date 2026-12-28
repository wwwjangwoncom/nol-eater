import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';

const root = process.cwd();
const docsDir = path.join(root, 'docs');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const mime = { '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png' };

const server = http.createServer((req, res) => {
  const urlPath = (req.url || '/').split('?')[0];
  let rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
  if (rel.endsWith('/')) rel += 'index.html';
  if (!/^[a-zA-Z0-9_./-]+$/.test(rel) || rel.includes('..')) { res.writeHead(404); return res.end(); }
  const f = path.join(docsDir, rel);
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': mime[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  res.end(fs.readFileSync(f));
});

await new Promise(r => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}/`;
const chrome = process.env.NOL_CHROMIUM || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const svgCollisionExpr = `(() => {
  const stage = document.getElementById('graph').getBoundingClientRect();
  const labels = [...document.querySelectorAll('#graph text')].filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }).map(el => {
    const r = el.getBoundingClientRect();
    return { text: el.textContent, left: r.left, top: r.top, right: r.right, bottom: r.bottom };
  });
  let collisions = 0;
  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++) {
      const a = labels[i], b = labels[j];
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0) collisions++;
    }
  }
  const clipped = labels.filter(l => l.left < stage.left - 0.5 || l.right > stage.right + 0.5 || l.top < stage.top - 0.5 || l.bottom > stage.bottom + 0.5).length;
  return {
    labels: labels.length,
    collisions,
    clipped,
    overflowX: document.documentElement.scrollWidth > window.innerWidth,
    brokenGlyphs: document.body.innerText.includes('\\uFFFD')
  };
})()`;

const viewports = [
  { name: 'mobile', width: 390, height: 844, mobile: true },
  { name: 'tablet', width: 768, height: 1024, mobile: true },
  { name: 'laptop', width: 1440, height: 900, mobile: false },
  { name: 'desktop', width: 1920, height: 1080, mobile: false }
];

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'nol-mega-vp-'));
const proc = spawn(chrome, [
  '--headless=new', '--disable-background-networking', '--disable-sync', '--no-first-run',
  '--no-default-browser-check', '--disable-extensions', '--remote-debugging-port=0',
  '--window-size=1920,1080', '--user-data-dir=' + profile, 'about:blank'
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
  throw Error('timeout: ' + expr);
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

  const results = [];

  for (const vp of viewports) {
    await call('Emulation.setDeviceMetricsOverride', { width: vp.width, height: vp.height, deviceScaleFactor: 1, mobile: vp.mobile });

    // 1. Verify docs/index.html (Landing + 10 Examples + EN/KR + High Contrast + CSP)
    await call('Page.navigate', { url: base + 'index.html' });
    await waitFor('window.landingReady === true');
    await sleep(120);

    const landEn = await evalJS(`(() => ({
      hero: document.getElementById('hero-title').textContent.trim(),
      hasCsp: !!document.querySelector('meta[http-equiv="Content-Security-Policy"]'),
      examples: document.querySelectorAll('.ex-card').length,
      ghHref: document.querySelector('a.gh-star')?.getAttribute('href'),
      overflowX: document.documentElement.scrollWidth > window.innerWidth,
      brokenGlyphs: document.body.innerText.includes('\\uFFFD')
    }))()`);
    assert.equal(landEn.hero, 'Let AI click once too.');
    assert.equal(landEn.hasCsp, true);
    assert.equal(landEn.examples, 10);
    assert.equal(landEn.ghHref, 'https://github.com/wwwjangwoncom/nol-eater');
    assert.equal(landEn.overflowX, false, `${vp.name} landing EN horizontal overflow`);
    assert.equal(landEn.brokenGlyphs, false);

    // Click all 10 example cards & verify SHA-256
    for (let i = 0; i < 10; i++) {
      await evalJS(`document.querySelectorAll('.ex-card')[${i}].click(); true`);
      const shaOk = await evalJS(`/^[a-f0-9]{64}$/.test(document.querySelector('.ex-sha code')?.textContent?.trim() || '')`);
      assert.equal(shaOk, true, `${vp.name} example ${i} SHA-256 invalid`);
    }

    // Switch to KR + High Contrast on landing
    await evalJS(`document.getElementById('btnLang').click(); document.getElementById('btnContrast').click(); true`);
    await sleep(80);
    const landKr = await evalJS(`({
      lang: document.documentElement.lang,
      contrast: document.documentElement.dataset.contrast,
      overflowX: document.documentElement.scrollWidth > window.innerWidth,
      brokenGlyphs: document.body.innerText.includes('\\uFFFD'),
      hasKr: document.body.innerText.includes('실무 파이프라인')
    })`);
    assert.equal(landKr.lang, 'ko');
    assert.equal(landKr.contrast, 'high');
    assert.equal(landKr.overflowX, false, `${vp.name} landing KR horizontal overflow`);
    assert.equal(landKr.brokenGlyphs, false);
    assert.equal(landKr.hasKr, true);

    // 2. Verify docs/demo/index.html (Overview + AI Models + EN/KR + High Contrast)
    await call('Page.navigate', { url: base + 'demo/index.html' });
    await waitFor('window.demoV2Ready === true');
    await sleep(200);
    const ov = await evalJS(svgCollisionExpr);
    assert.equal(ov.collisions, 0, `${vp.name} demo overview collisions`);
    assert.equal(ov.clipped, 0, `${vp.name} demo overview clipped`);
    assert.equal(ov.overflowX, false, `${vp.name} demo overview overflow`);

    await evalJS(`document.getElementById('btnModels').click(); true`);
    await waitFor(`window.demoState?.animation_state === 'settled' && window.demoState?.mode !== 'constellations'`);
    await sleep(160);
    const mod = await evalJS(svgCollisionExpr);
    assert.equal(mod.collisions, 0, `${vp.name} demo AI models collisions`);
    assert.equal(mod.clipped, 0, `${vp.name} demo AI models clipped`);
    assert.equal(mod.overflowX, false, `${vp.name} demo AI models overflow`);

    // Toggle KR + HC on demo
    await evalJS(`document.getElementById('btnLang').click(); document.getElementById('btnContrast').click(); true`);
    await sleep(80);
    const demoKr = await evalJS(`({
      lang: document.documentElement.lang,
      contrast: document.documentElement.dataset.contrast,
      overflowX: document.documentElement.scrollWidth > window.innerWidth,
      brokenGlyphs: document.body.innerText.includes('\\uFFFD')
    })`);
    assert.equal(demoKr.lang, 'ko');
    assert.equal(demoKr.contrast, 'high');
    assert.equal(demoKr.overflowX, false, `${vp.name} demo KR overflow`);
    assert.equal(demoKr.brokenGlyphs, false);

    results.push({
      viewport: `${vp.name} (${vp.width}x${vp.height})`,
      landing_en_kr_hc: 'PASS',
      examples_10_sha: 'PASS',
      demo_overview_collisions: ov.collisions,
      demo_models_collisions: mod.collisions,
      clipped: ov.clipped + mod.clipped,
      overflowX: false
    });
  }

  assert.deepEqual(consoleErrors, [], `Console errors: ${JSON.stringify(consoleErrors)}`);
  assert.deepEqual(ext, [], `External requests: ${JSON.stringify(ext)}`);

  console.log(JSON.stringify({
    status: 'PASS',
    viewports_verified: results.length,
    console_errors: 0,
    external_cdn_requests: 0,
    strict_csp: true,
    results
  }, null, 2));
} finally {
  if (ws) ws.close();
  proc.kill();
  server.close();
  await sleep(300);
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
}
