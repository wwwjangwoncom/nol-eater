#!/usr/bin/env node
/**
 * NOL-EATER v3 Phase P17: Brand Asset Full Pack (12 crisp Chromium-rendered PNGs)
 * - 5 Thumbnails (1280x720)
 * - 5 OG Cards (1200x630)
 * - 1 X Header Banner (1500x500)
 * - 1 GitHub Social Preview (1280x640)
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchChromium } from './v3_chromium_qa.mjs';

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), '..');
const OUT_DIR = path.join(REPO_ROOT, 'docs', 'social', 'brand');
fs.mkdirSync(OUT_DIR, { recursive: true });

const ASSETS = [
  // 5 Thumbnails (1280x720)
  { file: 'thumb-01-launch.png', w: 1280, h: 720, tag: 'OFFICIAL LAUNCH FILM · 60S', title: 'Let AI Click Once Too.', sub: '22.91s → 0.40s (5,580% faster) · 0 Runtime LLM Calls', accent: '#82f5e8', stat: '5,580% FASTER' },
  { file: 'thumb-02-4lang.png', w: 1280, h: 720, tag: '4-LANGUAGE DETERMINISM', title: 'Python · JS · Rust · C++', sub: '72/72 Identical SHA-256 + 5,000 Fuzz Cases · 0 Divergences', accent: '#ffd28b', stat: '72/72 SHA MATCH' },
  { file: 'thumb-03-reuse.png', w: 1280, h: 720, tag: 'INCREMENTAL DAG ENGINE', title: '99.8% Node Reuse', sub: '1,000 Nodes · 10,000 Edges · Mutate 1 Root → Re-run 2 Nodes', accent: '#6ee7b7', stat: '99.8% REUSE' },
  { file: 'thumb-04-trace.png', w: 1280, h: 720, tag: 'TIME-TRAVEL DIFF & ROLLBACK', title: 'Pinpoint First Fault in <1ms', sub: 'trace_localize + Atomic State Preservation · Zero Corruption', accent: '#ff7b89', stat: 'ATOMIC ROLLBACK' },
  { file: 'thumb-05-mcp.png', w: 1280, h: 720, tag: 'MCP STDIO + P-256 PACKS', title: '1-Block Agent Integration', sub: 'Read-Only MCP Server (256 Cache) · ECDSA P-256 Signed Packs', accent: '#8bb8ff', stat: '0 RUNTIME LLM' },
  // 5 OG Cards (1200x630)
  { file: 'og-01-home.png', w: 1200, h: 630, tag: 'NOL-EATER v2.0-rc', title: 'Let AI click once too.', sub: 'Deterministic execution graph for AI agents · 4-language SHA parity · 0 runtime LLM', accent: '#82f5e8', stat: '0.40s LOCKED RUN' },
  { file: 'og-02-guide.png', w: 1200, h: 630, tag: 'TECHNICAL GUIDE', title: '5-Minute Quickstart & MCP Docs', sub: 'CLI Reference · 4-Language Architecture · ECDSA P-256 Security Boundary', accent: '#6ee7b7', stat: 'ZERO CDN DOCS' },
  { file: 'og-03-hub.png', w: 1200, h: 630, tag: 'NOL-HUB MARKETPLACE', title: '12 Signed Deterministic Nodes', sub: 'Live Search · SHA-256 Badges · 1-Click Connect to Pipeline Simulation', accent: '#ffd28b', stat: 'P-256 SIGNED' },
  { file: 'og-04-roi.png', w: 1200, h: 630, tag: 'COST & TOKEN SIMULATOR', title: 'Calculate Your Agent Token ROI', sub: 'Model Monthly & Annual Savings Across 50%–99.8% Deterministic Reuse', accent: '#82f5e8', stat: 'LIVE PAYBACK' },
  { file: 'og-05-benchmarks.png', w: 1200, h: 630, tag: 'RAW BENCHMARK RECEIPTS', title: '30-Pair Cold/Warm Boxplots', sub: 'Transparent bench.json Across Python, Rust, C++, and Node.js', accent: '#8bb8ff', stat: '30 PAIRS × 4' },
  // X Header Banner (1500x500)
  { file: 'x-header-1500x500.png', w: 1500, h: 500, tag: 'DETERMINISTIC EXECUTION GRAPH FOR AI AGENTS', title: 'NOL / EATER · Let AI Click Once Too.', sub: '22.91s → 0.40s · 4 Languages 72/72 SHA · 99.8% Reuse · 0 Runtime LLM Calls', accent: '#82f5e8', stat: 'v2.0-rc VERIFIED' },
  // GitHub Social Preview (1280x640)
  { file: 'github-social-preview-1280x640.png', w: 1280, h: 640, tag: 'GITHUB.COM/WWWJANGWONCOM/NOL-EATER', title: 'NOL-EATER · Deterministic Agent Graph', sub: 'Wire locked nodes once. Execute in ms with 0 runtime LLM calls across Python, JS, Rust, and C++.', accent: '#ffd28b', stat: '201 JOBS / 22.9ms' },
];

function buildHtml(a) {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{width:${a.w}px;height:${a.h}px;overflow:hidden;font-family:"Segoe UI",system-ui,sans-serif;
      background:radial-gradient(circle at 82% 20%, rgba(130,245,232,0.18), transparent 45%),
                 radial-gradient(circle at 18% 85%, rgba(255,210,139,0.12), transparent 45%),
                 linear-gradient(135deg,#040914 0%,#0b1a2f 58%,#061121 100%);
      color:#ecf7ff;display:flex;flex-direction:column;justify-content:space-between;padding:${Math.round(a.h * 0.09)}px ${Math.round(a.w * 0.06)}px;
      border:3px solid ${a.accent};}
    .top{display:flex;justify-content:space-between;align-items:center}
    .brand{font-weight:900;font-size:${Math.round(a.h * 0.042)}px;letter-spacing:0.16em}
    .brand span{color:#82f5e8}
    .pill{font:700 ${Math.round(a.h * 0.03)}px Consolas,monospace;color:${a.accent};border:1.5px solid ${a.accent};
      background:rgba(6,16,30,0.85);padding:8px 18px;border-radius:999px;letter-spacing:0.08em}
    .mid{max-width:86%}
    .tag{font:700 ${Math.round(a.h * 0.028)}px Consolas,monospace;color:${a.accent};letter-spacing:0.14em;margin-bottom:14px}
    h1{font-size:${Math.round(a.h * 0.11)}px;line-height:1.08;font-weight:900;margin-bottom:18px;letter-spacing:-0.02em}
    p{font-size:${Math.round(a.h * 0.042)}px;line-height:1.4;color:#a9c4dc}
    .bot{display:flex;justify-content:space-between;align-items:center;border-top:1px solid #233f59;padding-top:16px;
      font:600 ${Math.round(a.h * 0.026)}px Consolas,monospace;color:#82f5e8}
  </style></head><body>
    <div class="top"><div class="brand">NOL<span> / </span>EATER</div><div class="pill">${a.stat}</div></div>
    <div class="mid"><div class="tag">${a.tag}</div><h1>${a.title}</h1><p>${a.sub}</p></div>
    <div class="bot"><span>Python · Node.js · Rust · C++ · ECDSA P-256</span><span>0 External CDNs · Fact-Verified v2.0-rc</span></div>
  </body></html>`;
}

const cdp = await launchChromium();
const manifest = [];
try {
  for (const a of ASSETS) {
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: a.w, height: a.h, deviceScaleFactor: 1, mobile: false });
    const dataUrl = 'data:text/html;charset=utf-8,' + encodeURIComponent(buildHtml(a));
    await cdp.send('Page.navigate', { url: dataUrl });
    await new Promise((r) => setTimeout(r, 150));
    const shot = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
    const outPath = path.join(OUT_DIR, a.file);
    fs.writeFileSync(outPath, Buffer.from(shot.data, 'base64'));
    manifest.push({ file: a.file, width: a.w, height: a.h, bytes: fs.statSync(outPath).size });
  }
} finally {
  await cdp.close();
}

console.log(JSON.stringify({ generated: manifest.length, manifest }, null, 2));
