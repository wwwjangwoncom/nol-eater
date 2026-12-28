import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';

const root = process.cwd();
const docsDir = path.join(root, 'docs');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const mime = { '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8' };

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
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'nol-demo-v3-p27-'));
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
  await call('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
  await call('Page.navigate', { url: base + 'demo/index.html' });
  await waitFor('window.demoV2Ready === true');
  await sleep(250);

  // Phase 2: Live Wire Lab RUN
  await evalJS(`document.getElementById('btnLiveWire').click(); true`);
  await sleep(150);
  const p2 = await evalJS(`({ sha: document.getElementById('kpiSha').textContent.trim(), time: document.getElementById('kpiTime').textContent.trim(), llm: document.getElementById('kpiLlm').textContent.trim(), state: window.demoV3.liveRunner.getState() })`);
  assert.match(p2.sha, /^[a-f0-9]{64}$/, 'Phase 2 SHA-256 invalid');
  assert.equal(p2.llm, '0', 'Phase 2 runtime LLM must be 0');
  assert.equal(p2.state.lastRun.status, 'PASS');

  // Phase 3: Palette add + Detach wire + Re-wire
  await evalJS(`document.querySelectorAll('.palette-chip')[2].click(); true`);
  await evalJS(`document.querySelector('.wire-edge').dispatchEvent(new MouseEvent('click', { bubbles: true })); true`);
  const afterDetach = await evalJS(`({ edges: window.demoV3.liveRunner.getState().edgeCount, toast: document.getElementById('wireToast').textContent })`);
  assert.equal(afterDetach.edges, 2, 'Phase 3 detach should reduce edges to 2');
  assert(afterDetach.toast.includes('Detached'), 'Phase 3 detach toast missing');
  await evalJS(`document.querySelector('.wire-port.port-out[data-uid="n1"]').dispatchEvent(new MouseEvent('click', { bubbles: true })); document.querySelector('.wire-port.port-in[data-uid="n2"]').dispatchEvent(new MouseEvent('click', { bubbles: true })); true`);
  const afterAttach = await evalJS(`({ edges: window.demoV3.liveRunner.getState().edgeCount, toast: document.getElementById('wireToast').textContent })`);
  assert.equal(afterAttach.edges, 3, 'Phase 3 attach should restore edges to 3');
  assert(afterAttach.toast.includes('Installed'), 'Phase 3 install toast missing');

  // Phase 4: trace_localize Bug Injection
  await evalJS(`document.getElementById('btnInjectBug').click(); true`);
  await sleep(150);
  const p4 = await evalJS(`({ faultNodes: document.querySelectorAll('.wire-node.wire-state-fault').length, meta: document.getElementById('metaPre').textContent })`);
  assert.equal(p4.faultNodes, 1, 'Phase 4 must highlight 1 fault node in red');
  assert(p4.meta.includes('trace_localize') && p4.meta.includes('bug.corrupt_schema.v1'), 'Phase 4 trace_localize JSON missing');

  // Phase 5: Before vs After Simulator
  await evalJS(`document.getElementById('btnCompare').click(); true`);
  await sleep(600);
  const p5 = await evalJS(`({ chartLines: document.querySelectorAll('#cmpChartSvg polyline').length, afterLlm: document.getElementById('cmpAfterLlm').textContent, beforeMs: document.getElementById('cmpBeforeMs').textContent })`);
  assert.equal(p5.chartLines, 2, 'Phase 5 chart must render 2 polylines');
  assert.equal(p5.afterLlm, '0', 'Phase 5 NOL-EATER LLM must be 0');

  // Phase 6: 100K Canvas LOD
  await evalJS(`document.getElementById('btnLod100k').click(); true`);
  await sleep(250);
  await evalJS(`document.getElementById('btnZoomIn').click(); document.getElementById('btnZoomIn').click(); document.getElementById('btnZoomIn').click(); true`);
  await sleep(250);
  const p6 = await evalJS(`({ hud: document.getElementById('lodHud').textContent, stats: window.demoV3.lod100k.getStats() })`);
  assert.equal(p6.stats.totalNodes, 100000, 'Phase 6 must render 100,000 nodes');
  assert.equal(p6.stats.labelOverlap, 0, 'Phase 6 measured label overlap must be zero');
  assert.equal(p6.stats.pointCount, 100000, 'Phase 6 synthetic points must remain explicitly 100,000');
  assert.equal(p6.stats.sourceNodes, 135, 'Phase 6 must separately count 135 actual graph nodes');
  assert(p6.hud.includes('100K synthetic') && p6.hud.includes('Actual nodes: 135'), 'Phase 6 HUD must distinguish fixture and actual graph');

  // Phase 7: Ctrl+K Command Palette
  await evalJS(`document.getElementById('btnCmdPalette').click(); true`);
  await sleep(100);
  await evalJS(`(() => { const i = document.getElementById('cmdInput'); i.value = 'gemini-4-carbon-medium'; i.dispatchEvent(new Event('input')); i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); })()`);
  await sleep(300);
  const p7 = await evalJS(`({ feature: document.getElementById('feature').textContent, sha: document.getElementById('kpiSha').textContent.trim(), open: window.demoV3.cmdPalette.isOpen() })`);
  assert.equal(p7.feature, 'gemini-4-carbon-medium', 'Phase 7 Ctrl+K jump failed');
  assert.match(p7.sha, /^[a-f0-9]{64}$/, 'Phase 7 node SHA missing');
  assert.equal(p7.open, false, 'Phase 7 palette should close after select');

  assert.deepEqual(consoleErrors, [], `Console errors: ${JSON.stringify(consoleErrors)}`);
  assert.deepEqual(ext, [], `External requests: ${JSON.stringify(ext)}`);

  console.log(JSON.stringify({ status: 'PASS', phase2_sha: p2.sha, phase3_attach_detach: 'PASS', phase4_fault_nodes: p4.faultNodes, phase5_chart: p5.chartLines, phase6_lod100k: p6.stats, phase7_palette_jump: p7.feature, console_errors: 0, external_requests: 0 }, null, 2));
} finally {
  if (ws) ws.close();
  proc.kill();
  server.close();
  await sleep(300);
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
}
