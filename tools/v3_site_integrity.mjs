#!/usr/bin/env node
/**
 * NOL-EATER v3 Phase P18: Static Site Unified Integrity Manifest
 * - Crawls all HTML files under docs/ (excluding legacy archive subfolders if not linked)
 * - Verifies 0 broken internal links (404 = 0) across href/src
 * - Generates SHA-256 manifest (docs/V3_SITE_INTEGRITY_MANIFEST.json) for all v3 Studio files
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), '..');
const DOCS_ROOT = path.join(REPO_ROOT, 'docs');

const HTML_TARGETS = [
  'index.html',
  'demo/index.html',
  'guide/index.html',
  'hub/index.html',
  'replay/index.html',
  'roi/index.html',
  'benchmarks/index.html',
  'deck/index.html',
  'investor/index.html',
  'press/index.html',
];

const brokenLinks = [];
const checkedLinks = [];

for (const relHtml of HTML_TARGETS) {
  const fullHtml = path.join(DOCS_ROOT, relHtml);
  const content = fs.readFileSync(fullHtml, 'utf8');
  const re = /(?:href|src)="([^"]+)"/g;
  let m;
  while ((m = re.exec(content)) !== null) {
    const raw = m[1];
    if (raw.startsWith('http://') || raw.startsWith('https://') || raw.startsWith('#') || raw.startsWith('data:') || raw.startsWith('mailto:')) {
      continue;
    }
    const clean = raw.split('?')[0].split('#')[0];
    if (!clean) continue;
    const resolved = path.resolve(path.dirname(fullHtml), clean);
    const exists = fs.existsSync(resolved);
    checkedLinks.push({ from: relHtml, target: raw, exists });
    if (!exists) brokenLinks.push({ from: relHtml, target: raw, resolved });
  }
}

function walkFiles(dir, base = dir) {
  let out = [];
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) out = out.concat(walkFiles(full, base));
    else out.push(path.relative(base, full).replace(/\\/g, '/'));
  }
  return out;
}

const STUDIO_PREFIXES = [
  'index.html', 'landing.css', 'landing.mjs', 'i18n.mjs', 'examples_gallery.mjs',
  'studio_shared.css', 'tour.css', 'tour.mjs',
  'guide/', 'hub/', 'replay/', 'roi/', 'benchmarks/', 'deck/', 'investor/', 'press/',
  'social/nol-eater-v3-', 'social/brand/',
];

const allDocs = walkFiles(DOCS_ROOT).filter((rel) =>
  STUDIO_PREFIXES.some((p) => rel === p || rel.startsWith(p))
).sort();

const files = allDocs.map((rel) => {
  const full = path.join(DOCS_ROOT, rel);
  const buf = fs.readFileSync(full);
  const sha256 = crypto.createHash('sha256').update(buf).digest('hex');
  return { path: `docs/${rel}`, bytes: buf.length, sha256 };
});

const manifest = {
  version: 'v3-overnight-studio',
  generated_at: new Date().toISOString(),
  html_pages_checked: HTML_TARGETS.length,
  internal_links_checked: checkedLinks.length,
  broken_internal_links: brokenLinks.length,
  broken_details: brokenLinks,
  file_count: files.length,
  total_bytes: files.reduce((a, b) => a + b.bytes, 0),
  files,
};

const outPath = path.join(DOCS_ROOT, 'V3_SITE_INTEGRITY_MANIFEST.json');
fs.writeFileSync(outPath, JSON.stringify(manifest, null, 2));
console.log(JSON.stringify({
  htmlPages: manifest.html_pages_checked,
  linksChecked: manifest.internal_links_checked,
  brokenLinks: manifest.broken_internal_links,
  manifestFiles: manifest.file_count,
  totalBytes: manifest.total_bytes,
}, null, 2));

process.exit(brokenLinks.length === 0 ? 0 : 1);
