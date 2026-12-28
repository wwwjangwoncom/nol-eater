export function createLod100kViewer(canvasEl, hudEl) {
  const ctx = canvasEl.getContext('2d');
  const TOTAL = 100000;
  const CLUSTERS = 38;

  // Deterministic LCG PRNG (zero Math.random drift)
  let seed = 0x1a36c98;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 0xffffffff;
  };

  // Build 38 constellation centers + 100,000 typed-array coordinates (fast, low memory)
  const clusterNames = [
    'AGENT', 'BRIEFING', 'BUILD', 'CALENDAR', 'COMMUNITY', 'CUSTOMS', 'DAILY', 'DEALS', 'DEBUG', 'DEMO',
    'DEV', 'GITHUB', 'LAUNCH', 'MAIL', 'MEDIA', 'META', 'NOTION', 'PATEC', 'PLUGIN', 'PROFILE',
    'PROMO', 'QA', 'RADAR', 'RELEASE', 'REPO', 'SLACK', 'SOCIAL', 'TASK', 'UNIVERSE', 'AI ANTIGRAVITY',
    'AI CLAUDE', 'AI CODEX', 'AI GEMINI', 'RESOURCE DRIVE', 'RESOURCE GITHUB', 'RESOURCE NOTION', 'PLUGIN FIXTURE', 'BENCH 100K'
  ];
  const clusters = [];
  for (let c = 0; c < CLUSTERS; c++) {
    const ring = c < 12 ? 0 : c < 28 ? 1 : 2;
    const ringCount = ring === 0 ? 12 : ring === 1 ? 16 : 10;
    const idx = ring === 0 ? c : ring === 1 ? c - 12 : c - 28;
    const ang = -Math.PI / 2 + (idx / ringCount) * Math.PI * 2 + (ring * 0.2);
    const rx = ring === 0 ? 220 : ring === 1 ? 470 : 780;
    const ry = ring === 0 ? 150 : ring === 1 ? 320 : 530;
    clusters.push({
      id: c,
      name: clusterNames[c],
      x: Math.cos(ang) * rx,
      y: Math.sin(ang) * ry,
      count: 0,
      color: ring === 2 ? '#82f5e8' : ring === 1 ? '#58b7b1' : '#ffd28b'
    });
  }

  const xs = new Float32Array(TOTAL);
  const ys = new Float32Array(TOTAL);
  const cs = new Uint8Array(TOTAL);
  for (let i = 0; i < TOTAL; i++) {
    const c = i % CLUSTERS;
    const cl = clusters[c];
    cl.count++;
    const a = rand() * Math.PI * 2;
    const r = Math.sqrt(rand()) * (c >= 28 ? 95 : 58);
    xs[i] = cl.x + Math.cos(a) * r;
    ys[i] = cl.y + Math.sin(a) * r;
    cs[i] = c;
  }

  let camX = 0, camY = 0, scale = 0.52;
  let dragging = false, lastX = 0, lastY = 0;
  let active = false, rafId = 0;
  let frameTimes = [], lastDrawMs = 0, measuredFps = 60, visibleRendered = 0, labelsDrawn = 0;

  function resize() {
    const rect = canvasEl.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(300, Math.round(rect.width));
    const h = Math.max(260, Math.round(rect.height));
    if (canvasEl.width !== Math.round(w * dpr) || canvasEl.height !== Math.round(h * dpr)) {
      canvasEl.width = Math.round(w * dpr);
      canvasEl.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    return { w, h };
  }

  function renderFrame(now) {
    const t0 = performance.now();
    const { w, h } = resize();
    ctx.clearRect(0, 0, w, h);

    // Subtle radial background
    const grad = ctx.createRadialGradient(w * 0.5, h * 0.5, 20, w * 0.5, h * 0.5, Math.max(w, h) * 0.65);
    grad.addColorStop(0, '#132b45');
    grad.addColorStop(0.5, '#071423');
    grad.addColorStop(1, '#040912');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    const cx = w / 2, cy = h / 2;
    const toScreenX = x => (x - camX) * scale + cx;
    const toScreenY = y => (y - camY) * scale + cy;

    // LOD mode: coarse cluster clouds vs zoomed leaf stars
    const detailMode = scale >= 1.6;
    const step = detailMode ? 1 : scale >= 0.9 ? 4 : 10;
    visibleRendered = 0;

    // Draw constellation orbits in coarse mode
    if (!detailMode) {
      ctx.strokeStyle = 'rgba(72, 122, 160, 0.25)';
      ctx.lineWidth = 1;
      for (const [rx, ry] of [[220, 150], [470, 320], [780, 530]]) {
        ctx.beginPath();
        ctx.ellipse(toScreenX(0), toScreenY(0), rx * scale, ry * scale, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Draw star field (spatial culling + LOD stride)
    for (let i = 0; i < TOTAL; i += step) {
      const sx = toScreenX(xs[i]);
      if (sx < -4 || sx > w + 4) continue;
      const sy = toScreenY(ys[i]);
      if (sy < -4 || sy > h + 4) continue;
      ctx.fillStyle = clusters[cs[i]].color;
      ctx.globalAlpha = detailMode ? 0.88 : 0.48;
      const sz = detailMode ? 2.2 : 1.3;
      ctx.fillRect(sx, sy, sz, sz);
      visibleRendered++;
    }
    ctx.globalAlpha = 1;

    // Draw collision-free cluster labels using strict screen-space bbox occlusion list
    const placedBoxes = [];
    const collides = (b) => placedBoxes.some(o => b.x1 < o.x2 + 6 && b.x2 > o.x1 - 6 && b.y1 < o.y2 + 4 && b.y2 > o.y1 - 4);
    ctx.font = '700 11px "Segoe UI", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    labelsDrawn = 0;

    for (const cl of clusters) {
      const sx = toScreenX(cl.x);
      const sy = toScreenY(cl.y);
      if (sx < 40 || sx > w - 40 || sy < 24 || sy > h - 24) continue;
      const label = `${cl.name} (${cl.count})`;
      const tw = ctx.measureText(label).width + 14;
      const th = 20;
      const box = { x1: sx - tw / 2, y1: sy - th / 2, x2: sx + tw / 2, y2: sy + th / 2 };
      if (collides(box)) continue;
      placedBoxes.push(box);
      ctx.fillStyle = 'rgba(11, 27, 43, 0.88)';
      ctx.strokeStyle = 'rgba(130, 245, 232, 0.55)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(box.x1, box.y1, tw, th, 6);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#e8f7ff';
      ctx.fillText(label, sx, sy);
      labelsDrawn++;
    }

    lastDrawMs = performance.now() - t0;
    frameTimes.push(now);
    while (frameTimes.length > 1 && now - frameTimes[0] > 1000) frameTimes.shift();
    measuredFps = frameTimes.length > 1 ? Math.min(60, Math.round((frameTimes.length - 1) * 1000 / Math.max(1, now - frameTimes[0]))) : 60;

    if (hudEl) {
      hudEl.textContent = `100,000 nodes · ${CLUSTERS} clusters · LOD: ${detailMode ? 'LEAF' : 'CONSTELLATION'} · zoom ${scale.toFixed(2)}x · drawn ${visibleRendered.toLocaleString()} pts · ${labelsDrawn} labels (0 overlap) · ${lastDrawMs.toFixed(2)} ms · ${measuredFps} FPS`;
    }

    if (active) rafId = requestAnimationFrame(renderFrame);
  }

  canvasEl.addEventListener('wheel', ev => {
    ev.preventDefault();
    const factor = ev.deltaY > 0 ? 0.86 : 1.16;
    scale = Math.max(0.25, Math.min(8, scale * factor));
  }, { passive: false });

  canvasEl.addEventListener('pointerdown', ev => {
    dragging = true;
    lastX = ev.clientX;
    lastY = ev.clientY;
    canvasEl.setPointerCapture?.(ev.pointerId);
  });
  canvasEl.addEventListener('pointermove', ev => {
    if (!dragging) return;
    camX -= (ev.clientX - lastX) / scale;
    camY -= (ev.clientY - lastY) / scale;
    lastX = ev.clientX;
    lastY = ev.clientY;
  });
  canvasEl.addEventListener('pointerup', () => { dragging = false; });

  return {
    start() {
      if (active) return;
      active = true;
      frameTimes = [];
      rafId = requestAnimationFrame(renderFrame);
    },
    stop() {
      active = false;
      cancelAnimationFrame(rafId);
    },
    zoomIn() { scale = Math.min(8, scale * 1.45); },
    zoomOut() { scale = Math.max(0.25, scale * 0.7); },
    reset() { camX = 0; camY = 0; scale = 0.52; },
    getStats: () => ({ totalNodes: TOTAL, clusters: CLUSTERS, scale: +scale.toFixed(2), drawMs: +lastDrawMs.toFixed(2), fps: measuredFps, labelsDrawn })
  };
}
