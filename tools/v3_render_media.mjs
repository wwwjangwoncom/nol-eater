#!/usr/bin/env node
/**
 * NOL-EATER v3 Phases P15 & P16:
 * - P15: 60s 1080p Launch Film MP4 (300 real Chromium frames @ 1920x1080, 5fps -> 30fps H.264) + full ffmpeg decode check
 * - P16: 30s 1080x1920 Vertical Shorts MP4 (150 real Chromium retina frames) + 15s GIF (75 real frames) + full ffmpeg decode check
 */
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { startStaticServer, launchChromium } from './v3_chromium_qa.mjs';

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), '..');
const DOCS_ROOT = path.join(REPO_ROOT, 'docs');
const SOCIAL_DIR = path.join(DOCS_ROOT, 'social');
const SCRATCH_DIR = 'C:\\Users\\bangm\\.gemini\\antigravity\\brain\\717c4d41-27dd-4e8d-81cc-e7a8a0a3074f\\scratch\\v3-media-frames';
const FFMPEG = 'C:\\Users\\bangm\\AppData\\Local\\Programs\\Python\\Python313\\Lib\\site-packages\\imageio_ffmpeg\\binaries\\ffmpeg-win-x86_64-v9.0.2.exe';

fs.mkdirSync(SOCIAL_DIR, { recursive: true });
const frames1080 = path.join(SCRATCH_DIR, 'film1080');
const framesVert = path.join(SCRATCH_DIR, 'shorts1080x1920');
fs.rmSync(SCRATCH_DIR, { recursive: true, force: true });
fs.mkdirSync(frames1080, { recursive: true });
fs.mkdirSync(framesVert, { recursive: true });

async function snap(cdp, outFile) {
  const shot = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
  fs.writeFileSync(outFile, Buffer.from(shot.data, 'base64'));
}

async function nav(cdp, url, waitMs = 600) {
  await cdp.send('Page.navigate', { url });
  await new Promise((r) => setTimeout(r, waitMs));
}

async function ev(cdp, expression) {
  await cdp.send('Runtime.evaluate', { expression, awaitPromise: true });
}

function runFfmpeg(args) {
  execFileSync(FFMPEG, args, { stdio: 'pipe' });
}

function verifyDecode(filePath) {
  runFfmpeg(['-v', 'error', '-i', filePath, '-f', 'null', '-']);
  return { file: path.basename(filePath), bytes: fs.statSync(filePath).size, decodePass: true };
}

const { server, baseUrl } = await startStaticServer(DOCS_ROOT);
const cdp = await launchChromium();

try {
  // === P15: 300 real frames at 1920x1080 (6 scenes x 50 frames = 60.00s @ 5fps -> 30fps) ===
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
  let idx = 1;
  const captureN = async (n, stepFn) => {
    for (let i = 0; i < n; i++) {
      if (stepFn) await stepFn(i, n);
      await snap(cdp, path.join(frames1080, `f_${String(idx++).padStart(4, '0')}.png`));
    }
  };

  // Scene 1 (frames 1-50): Landing Hero -> 10-Workflow Gallery
  await nav(cdp, `${baseUrl}/index.html`, 700);
  await captureN(50, async (i) => {
    if (i === 18) await ev(cdp, `window.scrollTo(0, 520); document.querySelectorAll('.ex-card')[0]?.click();`);
    if (i === 30) await ev(cdp, `document.querySelectorAll('.ex-card')[3]?.click();`);
    if (i === 40) await ev(cdp, `document.querySelectorAll('.ex-card')[6]?.click();`);
  });

  // Scene 2 (frames 51-100): Live Wire Lab
  await nav(cdp, `${baseUrl}/demo/index.html?mode=wire`, 800);
  await captureN(50, async (i) => {
    if (i === 15) await ev(cdp, `document.querySelector('[data-i18n="btnRunWire"], #btnRunWire')?.click();`);
    if (i === 32) await ev(cdp, `document.querySelector('[data-i18n="btnInjectBug"], #btnInjectBug')?.click();`);
  });

  // Scene 3 (frames 101-150): Time-Travel Replay Diff (Red/Green nodes)
  await nav(cdp, `${baseUrl}/replay/index.html`, 700);
  await captureN(50, async (i) => {
    const step = Math.min(6, Math.max(1, Math.floor((i / 42) * 6) + 1));
    await ev(cdp, `const s=document.getElementById('stepSlider'); if(s){s.value='${step}'; s.dispatchEvent(new Event('input'));}`);
  });

  // Scene 4 (frames 151-200): 100K-Node Canvas LOD
  await nav(cdp, `${baseUrl}/demo/index.html?mode=lod100k`, 900);
  await captureN(50, async (i) => {
    if (i % 10 === 5) await ev(cdp, `window.dispatchEvent(new KeyboardEvent('keydown', { key: '+' }));`);
  });

  // Scene 5 (frames 201-250): ROI Calculator (99.8% preset) + Benchmarks Dashboard
  await nav(cdp, `${baseUrl}/roi/index.html`, 700);
  await captureN(25, async (i) => {
    if (i === 10) await ev(cdp, `document.querySelector('[data-reuse="99.8"]')?.click();`);
  });
  await nav(cdp, `${baseUrl}/benchmarks/index.html`, 800);
  await captureN(25, async (i) => {
    if (i === 12) await ev(cdp, `document.getElementById('btnCold')?.click();`);
  });

  // Scene 6 (frames 251-300): nol-hub Connect + Landing Star CTA
  await nav(cdp, `${baseUrl}/hub/index.html`, 700);
  await captureN(25, async (i) => {
    if (i === 8) await ev(cdp, `document.querySelector('.node-card:not(.connected) button')?.click();`);
    if (i === 16) await ev(cdp, `document.querySelector('.node-card:not(.connected) button')?.click();`);
  });
  await nav(cdp, `${baseUrl}/index.html`, 700);
  await captureN(25, async (i) => {
    if (i === 10) await ev(cdp, `window.scrollTo(0, 0);`);
  });

  // === P16: 150 real vertical frames at 540x960 @2x = 1080x1920 (30.00s @ 5fps -> 30fps) ===
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 540, height: 960, deviceScaleFactor: 2, mobile: true });
  let vIdx = 1;
  const capVert = async (n, stepFn) => {
    for (let i = 0; i < n; i++) {
      if (stepFn) await stepFn(i);
      await snap(cdp, path.join(framesVert, `v_${String(vIdx++).padStart(4, '0')}.png`));
    }
  };

  await nav(cdp, `${baseUrl}/index.html`, 700);
  await capVert(35, async (i) => { if (i === 18) await ev(cdp, `window.scrollTo(0, 420);`); });

  await nav(cdp, `${baseUrl}/replay/index.html`, 700);
  await capVert(35, async (i) => {
    const step = Math.min(6, Math.max(1, Math.floor((i / 30) * 6) + 1));
    await ev(cdp, `const s=document.getElementById('stepSlider'); if(s){s.value='${step}'; s.dispatchEvent(new Event('input'));}`);
  });

  await nav(cdp, `${baseUrl}/benchmarks/index.html`, 800);
  await capVert(40, async (i) => { if (i === 20) await ev(cdp, `window.scrollTo(0, 320);`); });

  await nav(cdp, `${baseUrl}/roi/index.html`, 700);
  await capVert(40, async (i) => {
    if (i === 10) await ev(cdp, `document.querySelector('[data-reuse="99.8"]')?.click();`);
    if (i === 22) await ev(cdp, `window.scrollTo(0, 460);`);
  });
} finally {
  await cdp.close();
  server.close();
}

const out60 = path.join(SOCIAL_DIR, 'nol-eater-v3-launch-60s-1080p.mp4');
const outShorts = path.join(SOCIAL_DIR, 'nol-eater-v3-shorts-30s-1080x1920.mp4');
const outGif = path.join(SOCIAL_DIR, 'nol-eater-v3-teaser-15s.gif');
const palettePng = path.join(SCRATCH_DIR, 'palette.png');

// Encode 60s 1080p MP4 (300 frames @ 5fps -> 30fps)
runFfmpeg([
  '-y', '-framerate', '5', '-i', path.join(frames1080, 'f_%04d.png'),
  '-vf', 'fps=30,scale=1920:1080',
  '-c:v', 'libx264', '-preset', 'medium', '-crf', '22', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
  out60,
]);

// Encode 30s 1080x1920 Vertical Shorts MP4 (150 frames @ 5fps -> 30fps)
runFfmpeg([
  '-y', '-framerate', '5', '-i', path.join(framesVert, 'v_%04d.png'),
  '-vf', 'fps=30,scale=1080:1920',
  '-c:v', 'libx264', '-preset', 'medium', '-crf', '22', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
  outShorts,
]);

// Encode 15s GIF (every 4th frame of 300 = 75 frames @ 5fps = 15.00s)
runFfmpeg([
  '-y', '-framerate', '20', '-i', path.join(frames1080, 'f_%04d.png'),
  '-vf', 'fps=5,scale=720:-1:flags=lanczos,palettegen=stats_mode=diff',
  palettePng,
]);
runFfmpeg([
  '-y', '-framerate', '20', '-i', path.join(frames1080, 'f_%04d.png'),
  '-i', palettePng,
  '-lavfi', 'fps=5,scale=720:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3',
  outGif,
]);

const results = [verifyDecode(out60), verifyDecode(outShorts), verifyDecode(outGif)];
console.log(JSON.stringify({ frames1080: 300, framesVert: 150, results }, null, 2));
