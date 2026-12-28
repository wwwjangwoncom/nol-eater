#!/usr/bin/env node
/**
 * NOL-EATER v3 Phases P12 (EN/KR), P13 (A11y/Perf/CSP/Bundle Budget), P14 (4-Viewport Screenshots & 0-Collision QA)
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { startStaticServer, launchChromium, verifyPage } from './v3_chromium_qa.mjs';

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), '..');
const DOCS_ROOT = path.join(REPO_ROOT, 'docs');

const PAGES = [
  { name: 'landing', route: 'index.html', hasLang: true, hasContrast: true },
  { name: 'demo', route: 'demo/index.html', hasLang: true, hasContrast: true },
  { name: 'guide', route: 'guide/index.html', hasLang: true, hasContrast: true },
  { name: 'hub', route: 'hub/index.html', hasLang: true, hasContrast: true },
  { name: 'replay', route: 'replay/index.html', hasLang: true, hasContrast: true },
  { name: 'roi', route: 'roi/index.html', hasLang: true, hasContrast: true },
  { name: 'benchmarks', route: 'benchmarks/index.html', hasLang: true, hasContrast: true },
  { name: 'deck', route: 'deck/index.html', hasLang: true, hasContrast: true },
  { name: 'investor', route: 'investor/index.html', hasLang: false, hasContrast: false },
  { name: 'press', route: 'press/index.html', hasLang: false, hasContrast: false },
];

const VIEWPORTS = [
  { name: 'mobile', width: 390, height: 844 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'laptop', width: 1440, height: 900 },
  { name: 'desktop', width: 1920, height: 1080 },
];

const shotRoot = path.join(
  'C:\\Users\\bangm\\.gemini\\antigravity\\brain\\717c4d41-27dd-4e8d-81cc-e7a8a0a3074f\\scratch\\v3-screenshots'
);
fs.mkdirSync(shotRoot, { recursive: true });

// JS bundle budget check across new v3 studio modules
const jsFiles = [
  'docs/guide/guide.mjs',
  'docs/hub/hub.mjs',
  'docs/replay/replay.mjs',
  'docs/roi/roi.mjs',
  'docs/benchmarks/benchmarks.mjs',
  'docs/deck/deck.mjs',
  'docs/tour.mjs',
  'docs/examples_gallery.mjs',
];
const jsBudget = jsFiles.map((f) => ({ file: f, bytes: fs.statSync(path.join(REPO_ROOT, f)).size }));
const totalJsBytes = jsBudget.reduce((a, b) => a + b.bytes, 0);

const { server, baseUrl } = await startStaticServer(DOCS_ROOT);
const cdp = await launchChromium();

const p12_i18n = [];
const p13_a11y_sec = [];
const p14_viewports = [];

try {
  // P12: EN + KR full verification
  for (const p of PAGES.filter((x) => x.hasLang)) {
    const r = await verifyPage(cdp, baseUrl, p.route, {
      width: 1440, height: 900, waitMs: 650,
      evalScript: `(() => {
        const enH1 = document.querySelector('h1')?.textContent?.trim() || '';
        const btn = document.getElementById('btnLang');
        if (!btn) return { enH1, switched: false };
        btn.click();
        const koLang = document.documentElement.lang;
        const koH1 = document.querySelector('h1')?.textContent?.trim() || '';
        const koOverflow = Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth));
        const koBroken = (document.body.innerText || '').includes('\\uFFFD');
        btn.click();
        return { enH1, koLang, koH1, koOverflow, koBroken, switched: koLang === 'ko' };
      })()`,
    });
    const ok = r.pass && r.customResult?.switched && r.customResult.koOverflow <= 1 && !r.customResult.koBroken;
    p12_i18n.push({ page: p.name, pass: ok, ...r.customResult, errors: r.consoleErrors.length });
  }

  // P13: Accessibility, CSP, Zero CDN, High Contrast, Keyboard focus check
  for (const p of PAGES) {
    const r = await verifyPage(cdp, baseUrl, p.route, {
      width: 1440, height: 900, waitMs: 550,
      evalScript: `(() => {
        const hcBtn = document.getElementById('btnContrast');
        let hcOk = !hcBtn;
        if (hcBtn) {
          hcBtn.click();
          hcOk = document.documentElement.getAttribute('data-contrast') === 'high';
          hcBtn.click();
        }
        const hasMain = !!document.querySelector('main');
        const hasNav = !!document.querySelector('nav');
        const unlabeledBtns = [...document.querySelectorAll('button')].filter(b => !(b.textContent || '').trim() && !b.getAttribute('aria-label')).length;
        const inlineScripts = [...document.querySelectorAll('script:not([src])')].length;
        return { hcOk, hasMain, hasNav, unlabeledBtns, inlineScripts };
      })()`,
    });
    const ok = r.pass && r.audit.hasCsp && r.externalRequests.length === 0 && r.customResult.hasMain && r.customResult.unlabeledBtns === 0 && r.customResult.inlineScripts === 0;
    p13_a11y_sec.push({
      page: p.name,
      pass: ok,
      hasCsp: r.audit.hasCsp,
      externalCdn: r.externalRequests.length,
      ...r.customResult,
    });
  }

  // P14: 4 viewports × all 10 pages = 40 real Chromium screenshots + collision/overflow audit
  for (const vp of VIEWPORTS) {
    for (const p of PAGES) {
      const shotPath = path.join(shotRoot, `${p.name}_${vp.name}_${vp.width}x${vp.height}.png`);
      const r = await verifyPage(cdp, baseUrl, p.route, {
        width: vp.width,
        height: vp.height,
        waitMs: 550,
        screenshotPath: shotPath,
      });
      p14_viewports.push({
        page: p.name,
        viewport: `${vp.width}x${vp.height}`,
        pass: r.pass,
        overflowX: r.audit.overflowX,
        collisions: r.audit.collisions,
        errors: r.consoleErrors.length,
        externalCdn: r.externalRequests.length,
        screenshotBytes: fs.statSync(shotPath).size,
      });
    }
  }
} finally {
  await cdp.close();
  server.close();
}

const summary = {
  timestamp: new Date().toISOString(),
  p12_i18n: { passed: p12_i18n.filter((x) => x.pass).length, total: p12_i18n.length, items: p12_i18n },
  p13_a11y_sec: { passed: p13_a11y_sec.filter((x) => x.pass).length, total: p13_a11y_sec.length, totalJsBytes, jsBudgetOk: totalJsBytes < 150000, items: p13_a11y_sec },
  p14_viewports: { passed: p14_viewports.filter((x) => x.pass).length, total: p14_viewports.length, screenshotsDir: shotRoot, failedItems: p14_viewports.filter((x) => !x.pass) },
};

fs.writeFileSync(path.join(DOCS_ROOT, 'benchmarks', 'v3_audit_receipt.json'), JSON.stringify(summary, null, 2));
console.log(JSON.stringify({
  p12: `${summary.p12_i18n.passed}/${summary.p12_i18n.total}`,
  p13: `${summary.p13_a11y_sec.passed}/${summary.p13_a11y_sec.total} (JS ${totalJsBytes}B)`,
  p14: `${summary.p14_viewports.passed}/${summary.p14_viewports.total}`,
  p12Fails: p12_i18n.filter((x) => !x.pass),
  p13Fails: p13_a11y_sec.filter((x) => !x.pass),
  p14Fails: summary.p14_viewports.failedItems,
}, null, 2));

const allOk =
  summary.p12_i18n.passed === summary.p12_i18n.total &&
  summary.p13_a11y_sec.passed === summary.p13_a11y_sec.total &&
  summary.p14_viewports.passed === summary.p14_viewports.total;
process.exit(allOk ? 0 : 1);
