const FALLBACK_CLUSTERS = [
  'AGENT','BRIEFING','BUILD','CALENDAR','COMMUNITY','CUSTOMS','DAILY','DEALS','DEBUG','DEMO',
  'DEV','GITHUB','LAUNCH','MAIL','MEDIA','META','NOTION','PATEC','PLUGIN','PROFILE',
  'PROMO','QA','RADAR','RELEASE','REPO','SLACK','SOCIAL','TASK','UNIVERSE',
  'AI-ANTIGRAVITY','AI-CLAUDE','AI-CODEX','AI-GEMINI',
  'RESOURCE-DRIVE','RESOURCE-GITHUB','RESOURCE-NOTION','PLUGIN-FIXTURE','BENCH-100K'
];
const TOTAL_POINTS = 100000;
const PALETTE = ['#38bdf8','#a78bfa','#34d399','#fbbf24','#f472b6','#60a5fa','#fb7185','#2dd4bf'];

export function lcgAdvance(seed, steps) {
  let s = seed >>> 0;
  let accMult = 1;
  let accPlus = 0;
  let curMult = 1664525;
  let curPlus = 1013904223;
  let n = steps >>> 0;
  while (n > 0) {
    if (n & 1) {
      accMult = Math.imul(accMult, curMult) >>> 0;
      accPlus = (Math.imul(accPlus, curMult) + curPlus) >>> 0;
    }
    curPlus = Math.imul((curMult + 1) >>> 0, curPlus) >>> 0;
    curMult = Math.imul(curMult, curMult) >>> 0;
    n >>>= 1;
  }
  return (Math.imul(accMult, s) + accPlus) >>> 0;
}

export function samplePoint(i, c, px, py, seed = 0x1a36c98) {
  if (!Number.isNaN(px[i])) return false;
  let s = lcgAdvance(seed, i * 2);
  const u1 = ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296);
  const u2 = ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296);
  const spread = c.radius;
  const ang = u1 * Math.PI * 2;
  const rad = Math.pow(u2, 0.62) * spread;
  px[i] = c.cx + Math.cos(ang) * rad;
  py[i] = c.cy + Math.sin(ang) * rad * 0.82;
  return true;
}

function normKey(v) {
  return String(v ?? '').trim().toLowerCase();
}

// Index code units, not synthetic geometry points; normalization matches legacy search.
export function createHierarchySearchIndex() {
  const entries=new Map(), postings=new Map(), groups=new Map();
  let next=0, updates=0;
  const key=(kind,id)=>kind+'\0'+id;
  function grams(s){const set=new Set();for(let n=1;n<=3;n++)for(let i=0;i+n<=s.length;i++)set.add(s.slice(i,i+n));return set;}
  function remove(kind,id){const k=key(kind,id),old=entries.get(k);if(!old)return false;
    for(const g of old.grams){const set=postings.get(g);set.delete(k);if(!set.size)postings.delete(g);}
    const members=groups.get(old.domainId);members.delete(k);if(!members.size)groups.delete(old.domainId);entries.delete(k);updates++;return true;
  }
  function upsert(row){const kind=row.kind,id=String(row.id),label=String(row.label??id),domainId=String(row.domainId??id);
    const k=key(kind,id),old=entries.get(k);
    if(old&&old.label===label&&old.domainId===domainId)return false;
    const order=old?.order??next++;if(old)remove(kind,id);
    const a=normKey(id),b=normKey(label),gs=new Set([...grams(a),...grams(b)]);
    entries.set(k,{kind,id,label,domainId,order,a,b,grams:gs});
    for(const g of gs){if(!postings.has(g))postings.set(g,new Set());postings.get(g).add(k);}
    if(!groups.has(domainId))groups.set(domainId,new Set());groups.get(domainId).add(k);updates++;return true;
  }
  function search(q,{limit=12,domainId=null,preferExact=false}={}){
    q=normKey(q);limit=Math.max(0,Math.min(Number.isInteger(limit)?limit:12,entries.size));if(!q||!limit)return {hits:[],candidates:0,visited:0};
    const n=Math.min(q.length,3),gs=new Set();for(let i=0;i+n<=q.length;i++)gs.add(q.slice(i,i+n));
    const lists=[...gs].map(g=>postings.get(g)||new Set()).sort((a,b)=>a.size-b.size);
    if(domainId!==null)lists.push(groups.get(String(domainId))||new Set());
    lists.sort((a,b)=>a.size-b.size);let visited=0;const hits=[];
    const exact=e=>e.a===q||e.b===q;
    const compare=(a,b)=>(a.kind==='domain'?0:1)-(b.kind==='domain'?0:1)||(preferExact?(Number(exact(b))-Number(exact(a))):0)||a.order-b.order;
    // The smallest posting is a superset; the exact substring and domain test
    // below are definitive. Dense postings favor a contiguous Map-value scan
    // rather than repeated set membership / key lookups. Bounded top-k still
    // preserves original insertion priority, including after upsert.
    const dense=lists[0].size>=entries.size/5;
    const candidates=dense?entries.values():lists[0];
    for(const item of candidates){
      visited++;if(!dense&&!lists.every(set=>set.has(item)))continue;const e=dense?item:entries.get(item);
      if(domainId!==null&&e.domainId!==String(domainId))continue;
      if(!e.a.includes(q)&&!e.b.includes(q))continue;
      if(hits.length===limit&&compare(e,hits[hits.length-1])>=0)continue;
      let lo=0,hi=hits.length;while(lo<hi){const mid=(lo+hi)>>1;if(compare(e,hits[mid])<0)hi=mid;else lo=mid+1;}
      hits.splice(lo,0,e);if(hits.length>limit)hits.pop();
    }
    return {hits:hits.map(({kind,id,label,domainId})=>({kind,id,label,domainId})),candidates:lists[0].size,visited};
  }
  return {upsert,remove,search,stats:()=>({entries:entries.size,groups:groups.size,updates,postings:postings.size})};
}

function boxesOverlap(a, b) {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
}

function buildDataset(options) {
  const rawDomains = Array.isArray(options?.domains) && options.domains.length ? options.domains : null;
  const rawNodes = Array.isArray(options?.registryGraph?.nodes) ? options.registryGraph.nodes : [];
  let clusters = [];
  let realNodes = [];
  let sourceNodes = 0;

  if (rawDomains) {
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const d of rawDomains) {
      const x = Number(d.x) || 0, y = Number(d.y) || 0;
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
    const midX = (minX + maxX) / 2, midY = (minY + maxY) / 2;
    const sx = (maxX - minX) > 1e-6 ? 1600 / (maxX - minX) : 1;
    const sy = (maxY - minY) > 1e-6 ? 1060 / (maxY - minY) : 1;
    const domainByMember = new Map();
    clusters = rawDomains.map((d, idx) => {
      const members = Array.isArray(d.members) ? d.members.map(String) : [];
      const id = String(d.id ?? `DOMAIN-${idx}`);
      for (const m of members) domainByMember.set(m, id);
      return {
        id, group: String(d.group ?? 'domain'), label: String(d.group ?? d.id ?? 'domain'),
        cx: ((Number(d.x) || 0) - midX) * sx,
        cy: ((Number(d.y) || 0) - midY) * sy,
        actualCount: Number(d.count) || members.length,
        members, color: PALETTE[idx % PALETTE.length],
        start: 0, end: 0, count: 0, minX: 0, maxX: 0, minY: 0, maxY: 0, radius: 60
      };
    });
    const clusterMap = new Map(clusters.map(c => [c.id, c]));
    realNodes = rawNodes.map(n => {
      const id = String(n.id);
      const domainId = domainByMember.get(id) || String(n.domain || n.group || '');
      const parent = clusterMap.get(domainId);
      const x = Number.isFinite(n.x) ? (n.x - midX) * sx : (parent ? parent.cx : 0);
      const y = Number.isFinite(n.y) ? (n.y - midY) * sy : (parent ? parent.cy : 0);
      return { id, label: String(n.label || n.name || id), x, y, domainId };
    });
    sourceNodes = rawNodes.length || clusters.reduce((acc, c) => acc + c.actualCount, 0);
  } else {
    const rings = [
      { count: 12, rx: 220, ry: 150, off: -Math.PI/2 },
      { count: 16, rx: 470, ry: 320, off: -Math.PI/2 + 0.2 },
      { count: 10, rx: 780, ry: 530, off: -Math.PI/2 + 0.4 }
    ];
    let idx = 0;
    for (const r of rings) {
      for (let k = 0; k < r.count && idx < FALLBACK_CLUSTERS.length; k++, idx++) {
        const a = (k / r.count) * Math.PI * 2 + r.off;
        clusters.push({
          id: FALLBACK_CLUSTERS[idx], group: 'fixture-ring', label: FALLBACK_CLUSTERS[idx],
          cx: Math.cos(a) * r.rx, cy: Math.sin(a) * r.ry,
          actualCount: 0, members: [], color: PALETTE[idx % PALETTE.length],
          start: 0, end: 0, count: 0, minX: 0, maxX: 0, minY: 0, maxY: 0, radius: 75
        });
      }
    }
  }

  const px = new Float32Array(TOTAL_POINTS);
  const py = new Float32Array(TOTAL_POINTS);
  // NaN is an unmaterialized sentinel; no additional per-point cache storage.
  px.fill(NaN);
  const weights = clusters.map(c => 1 + Math.sqrt(Math.max(0, c.actualCount)));
  const totalW = weights.reduce((a, b) => a + b, 0) || 1;
  let offset = 0;
  let wMinX = Infinity, wMaxX = -Infinity, wMinY = Infinity, wMaxY = -Infinity;

  for (let ci = 0; ci < clusters.length; ci++) {
    const c = clusters[ci];
    const alloc = ci === clusters.length - 1
      ? TOTAL_POINTS - offset
      : Math.max(1, Math.round((weights[ci] / totalW) * TOTAL_POINTS));
    c.start = offset;
    c.count = Math.max(0, Math.min(alloc, TOTAL_POINTS - offset));
    c.end = c.start + c.count;
    const spread = 42 + Math.min(72, Math.sqrt(c.count) * 1.15);
    c.radius = spread;
    // Conservative deterministic envelope; no valid synthetic point is dropped.
    // Include Float32-rounded outward extrema so sampled coordinates remain inside.
    const bMinX = Math.min(c.cx - spread, Math.fround(c.cx - spread));
    const bMaxX = Math.max(c.cx + spread, Math.fround(c.cx + spread));
    const bMinY = Math.min(c.cy - spread * 0.82, Math.fround(c.cy - spread * 0.82));
    const bMaxY = Math.max(c.cy + spread * 0.82, Math.fround(c.cy + spread * 0.82));
    c.minX = bMinX; c.maxX = bMaxX; c.minY = bMinY; c.maxY = bMaxY;
    if (bMinX < wMinX) wMinX = bMinX; if (bMaxX > wMaxX) wMaxX = bMaxX;
    if (bMinY < wMinY) wMinY = bMinY; if (bMaxY > wMaxY) wMaxY = bMaxY;
    offset = c.end;
  }

  return { clusters, realNodes, sourceNodes, edges: Array.isArray(options?.registryGraph?.edges) ? options.registryGraph.edges : [], px, py, bounds: { minX: wMinX, maxX: wMaxX, minY: wMinY, maxY: wMaxY } };
}

export function createLod100kViewer(canvasEl, hudEl, options = {}) {
  const ctx = canvasEl.getContext('2d', { alpha: false });
  const data = buildDataset(options);
  const { clusters, realNodes, sourceNodes, edges, px, py, bounds } = data;
  const clusterById = new Map(clusters.map(c => [c.id, c]));
  const nodeById = new Map(realNodes.map(n => [n.id, n]));
  const reducedMotion = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);

  let vw = canvasEl.clientWidth || canvasEl.width || 800;
  let vh = canvasEl.clientHeight || canvasEl.height || 530;
  let dpr = Math.min(window.devicePixelRatio || 1, 2);
  let bgCanvas = document.createElement('canvas');
  let active = false, dirty = true, rafId = 0, destroyed = false, hasStarted = false;
  let frameCount = 0, lastFrameTs = 0, fps = null, visibleRealNodes=0;
  let drawMs = 0, labelsDrawn = 0, visibleRendered = 0, visitedPoints = 0, labelOverlap = 0, materializedPoints = 0;
  let selectedIds = new Set(), focusedId = null, zoomAnchor = null;
  const cam = { x: 0, y: 0, scale: 0.5 };
  const target = { x: 0, y: 0, scale: 0.5 };
  const pointers = new Map();
  let dragState = null, pinchState = null, lastTap = { t: 0, x: 0, y: 0 };

  const worldW = Math.max(200, bounds.maxX - bounds.minX);
  const worldH = Math.max(200, bounds.maxY - bounds.minY);
  const worldCx = (bounds.minX + bounds.maxX) / 2;
  const worldCy = (bounds.minY + bounds.maxY) / 2;
  const fitScale = () => Math.max(0.08, Math.min((vw * 0.88) / worldW, (vh * 0.84) / worldH));

  function clampTarget() {
    const minS = fitScale() * 0.45, maxS = 24;
    target.scale = Math.max(minS, Math.min(maxS, target.scale));
    const padX = worldW * 0.65, padY = worldH * 0.65;
    target.x = Math.max(bounds.minX - padX, Math.min(bounds.maxX + padX, target.x));
    target.y = Math.max(bounds.minY - padY, Math.min(bounds.maxY + padY, target.y));
  }

  function rebuildBg() {
    bgCanvas.width = Math.max(1, Math.round(vw * dpr));
    bgCanvas.height = Math.max(1, Math.round(vh * dpr));
    const bctx = bgCanvas.getContext('2d');
    bctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const g = bctx.createRadialGradient(vw * 0.5, vh * 0.45, 20, vw * 0.5, vh * 0.5, Math.max(vw, vh) * 0.75);
    g.addColorStop(0, '#0f172a'); g.addColorStop(1, '#050814');
    bctx.fillStyle = g; bctx.fillRect(0, 0, vw, vh);
    bctx.strokeStyle = 'rgba(148,163,184,0.06)'; bctx.lineWidth = 1;
    for (let x = 0; x < vw; x += 64) { bctx.beginPath(); bctx.moveTo(x, 0); bctx.lineTo(x, vh); bctx.stroke(); }
    for (let y = 0; y < vh; y += 64) { bctx.beginPath(); bctx.moveTo(0, y); bctx.lineTo(vw, y); bctx.stroke(); }
  }

  function resize() {
    const rect = canvasEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nextW=Math.max(1,Math.round(rect.width)), nextH=Math.max(1,Math.round(rect.height)), nextDpr=Math.min(window.devicePixelRatio||1,2);
    if(nextW===vw&&nextH===vh&&nextDpr===dpr&&canvasEl.width===Math.round(nextW*nextDpr)&&canvasEl.height===Math.round(nextH*nextDpr)&&bgCanvas.width===canvasEl.width&&bgCanvas.height===canvasEl.height)return;
    vw=nextW;vh=nextH;dpr=nextDpr;
    canvasEl.width = Math.round(vw * dpr); canvasEl.height = Math.round(vh * dpr);
    rebuildBg(); clampTarget(); requestRender();
  }

  const toScreenX = wx => (wx - cam.x) * cam.scale + vw / 2;
  const toScreenY = wy => (wy - cam.y) * cam.scale + vh / 2;
  const toWorldX = sx => (sx - vw / 2) / cam.scale + cam.x;
  const toWorldY = sy => (sy - vh / 2) / cam.scale + cam.y;

  function requestRender() {
    dirty = true;
    if (active && !rafId && !destroyed) rafId = requestAnimationFrame(tick);
  }

  function zoomAt(factor, sx, sy) {
    const wx = (sx - vw / 2) / cam.scale + cam.x;
    const wy = (sy - vh / 2) / cam.scale + cam.y;
    const nextScale = Math.max(fitScale() * 0.45, Math.min(24, target.scale * factor));
    target.scale = nextScale;
    target.x = wx - (sx - vw / 2) / nextScale;
    target.y = wy - (sy - vh / 2) / nextScale;
    clampTarget();
    zoomAnchor = reducedMotion() ? null : { wx, wy, sx, sy };
    if (reducedMotion()) { cam.x = target.x; cam.y = target.y; cam.scale = target.scale; }
    requestRender();
  }

  function reset() {
    zoomAnchor = null; dragState = null; pinchState = null;
    target.x = worldCx; target.y = worldCy; target.scale = fitScale();
    cam.x = target.x; cam.y = target.y; cam.scale = target.scale;
    focusedId = null; selectedIds.clear(); updateBreadcrumb(); requestRender();
  }

  function setSelection(ids) {
    selectedIds = new Set(Array.isArray(ids) ? ids.map(String) : ids instanceof Set ? [...ids].map(String) : ids ? [String(ids)] : []);
    updateBreadcrumb(); requestRender();
  }

  function focus(query) {
    const q = normKey(query);
    if (!q) { reset(); return true; }
    const hit=searchIndex.search(q,{limit:1,preferExact:true}).hits[0];
    let c=hit?.kind==='domain'?clusterById.get(hit.id):null;
    let n=hit?.kind==='node'?nodeById.get(hit.id):null;
    if (!c && !n) return false;
    zoomAnchor = null;
    if (c) {
      focusedId = c.id; selectedIds = new Set([c.id]);
      const bw = Math.max(80, c.maxX - c.minX), bh = Math.max(80, c.maxY - c.minY);
      target.x = c.cx; target.y = c.cy;
      target.scale = Math.min(8, Math.max(fitScale() * 2.2, Math.min((vw * 0.55) / bw, (vh * 0.55) / bh)));
    } else {
      focusedId = n.id; selectedIds = new Set([n.id]);
      target.x = n.x; target.y = n.y; target.scale = Math.max(4.5, fitScale() * 5);
    }
    clampTarget();
    if (reducedMotion()) { cam.x = target.x; cam.y = target.y; cam.scale = target.scale; }
    updateBreadcrumb(); requestRender(); return true;
  }

  // DOM toolbar + minimap
  const parent = canvasEl.parentElement;
  let toolbarEl = null, minimapEl = null, mctx = null, searchEl = null, resultsEl = null, breadEl = null, clearBtn = null, recoveryEl = null;
  let searchMatches = [];
  const searchIndex=createHierarchySearchIndex();
  for(const c of clusters)searchIndex.upsert({id:c.id,kind:'domain',label:c.label,domainId:c.id});
  for(const n of realNodes)searchIndex.upsert({id:n.id,kind:'node',label:n.label,domainId:n.domainId});

  function updateBreadcrumb() {
    if (!breadEl) return;
    const label = id => clusterById.get(id)?.label || id;
    if (!focusedId) { breadEl.textContent = selectedIds.size ? `Overview / ${label([...selectedIds][0])}` : 'Overview'; return; }
    const node = nodeById.get(focusedId);
    breadEl.textContent = node && node.domainId ? `Overview / ${label(node.domainId)} / ${node.id}` : `Overview / ${label(focusedId)}`;
  }

  function renderResults(q) {
    if (!resultsEl) return;
    const nq = normKey(q);
    if (clearBtn) clearBtn.hidden = !nq;
    if (!nq) { resultsEl.innerHTML = ''; resultsEl.hidden = true; searchMatches = []; return; }
    searchMatches = searchIndex.search(nq,{limit:12}).hits;
    resultsEl.replaceChildren();
    searchMatches.forEach((h,i)=>{const btn=document.createElement('button');btn.type='button';btn.className='nol-lod-result';btn.dataset.idx=String(i);btn.setAttribute('role','option');const label=document.createElement('span');label.textContent=h.label;const small=document.createElement('small');small.textContent=h.kind;btn.append(label,small);resultsEl.append(btn);});
    if (!searchMatches.length) {const empty=document.createElement('div');empty.className='nol-lod-empty';empty.textContent='No matching domain or real node';resultsEl.append(empty);}
    resultsEl.hidden = false;
  }

  if (parent) {
    if (getComputedStyle(parent).position === 'static') parent.classList.add('nol-lod-host');
    if (!document.querySelector('link[href$="lod-ux.css"]')) {const link=document.createElement('link');link.rel='stylesheet';link.href=new URL('./lod-ux.css',import.meta.url).href;document.head.append(link);}
    toolbarEl = document.createElement('div');
    toolbarEl.className = 'nol-lod-toolbar';
    toolbarEl.setAttribute('role', 'toolbar');
    toolbarEl.setAttribute('aria-label', 'LOD Viewer Controls');
    toolbarEl.innerHTML = `
      <div class="nol-lod-search-wrap">
        <input type="search" class="nol-lod-search" data-testid="lod-search" aria-label="Search domains or real nodes" placeholder="Search domain/node (/)" autocomplete="off" />
        <button type="button" class="nol-lod-btn nol-lod-clear" data-testid="lod-clear" aria-label="Clear search" hidden>&times;</button>
        <div class="nol-lod-results" data-testid="lod-results" role="listbox" hidden></div>
      </div>
      <span class="nol-lod-breadcrumb" data-testid="lod-breadcrumb" aria-live="polite">Overview</span>
      <div class="nol-lod-actions">
        <button type="button" class="nol-lod-btn" data-testid="lod-zoom-in" aria-label="Zoom in">+</button>
        <button type="button" class="nol-lod-btn" data-testid="lod-zoom-out" aria-label="Zoom out">&minus;</button>
        <button type="button" class="nol-lod-btn nol-lod-home" data-testid="lod-reset" aria-label="Reset and fit overview">Reset / Fit</button>
      </div>`;
    parent.appendChild(toolbarEl);
    recoveryEl=document.createElement('div');recoveryEl.className='nol-lod-recovery';recoveryEl.hidden=true;recoveryEl.dataset.testid='lod-empty-recovery';const msg=document.createElement('div');msg.textContent='No stars in this view';const recover=document.createElement('button');recover.type='button';recover.className='nol-lod-btn nol-lod-home';recover.dataset.testid='lod-empty-reset';recover.textContent='Return to overview';recover.addEventListener('click',reset);recoveryEl.append(msg,recover);parent.append(recoveryEl);
    searchEl = toolbarEl.querySelector('[data-testid="lod-search"]');
    resultsEl = toolbarEl.querySelector('[data-testid="lod-results"]');
    breadEl = toolbarEl.querySelector('[data-testid="lod-breadcrumb"]');
    clearBtn = toolbarEl.querySelector('[data-testid="lod-clear"]');
    toolbarEl.querySelector('[data-testid="lod-zoom-in"]').addEventListener('click', () => zoomAt(1.35, vw / 2, vh / 2));
    toolbarEl.querySelector('[data-testid="lod-zoom-out"]').addEventListener('click', () => zoomAt(1 / 1.35, vw / 2, vh / 2));
    toolbarEl.querySelector('[data-testid="lod-reset"]').addEventListener('click', reset);
    clearBtn.addEventListener('click', () => { searchEl.value = ''; renderResults(''); searchEl.focus(); });
    searchEl.addEventListener('input', e => renderResults(e.target.value));
    searchEl.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); const pick = searchMatches[0]?.id || searchEl.value; if (focus(pick)) { resultsEl.hidden = true; canvasEl.focus(); } }
      else if (e.key === 'Escape') { searchEl.value = ''; renderResults(''); canvasEl.focus(); }
    });
    resultsEl.addEventListener('click', e => {
      const btn = e.target.closest('.nol-lod-result'); if (!btn) return;
      const item = searchMatches[Number(btn.dataset.idx)];
      if (item && focus(item.id)) { searchEl.value = item.label; resultsEl.hidden = true; }
    });

    minimapEl = document.createElement('canvas');
    minimapEl.className = 'nol-lod-minimap'; minimapEl.width = 148; minimapEl.height = 98;
    minimapEl.setAttribute('data-testid', 'lod-minimap'); minimapEl.setAttribute('aria-label', 'Overview minimap');
    parent.appendChild(minimapEl);
    mctx = minimapEl.getContext('2d');
    minimapEl.addEventListener('pointerdown', e => {
      const r = minimapEl.getBoundingClientRect();
      const nx = Math.max(0,Math.min(1,((e.clientX-r.left)/r.width*minimapEl.width-8)/(minimapEl.width-16))), ny = Math.max(0,Math.min(1,((e.clientY-r.top)/r.height*minimapEl.height-8)/(minimapEl.height-16)));
      zoomAnchor = null;
      target.x = bounds.minX + nx * worldW; target.y = bounds.minY + ny * worldH;
      clampTarget(); cam.x = target.x; cam.y = target.y; requestRender();
    });
  }

  function drawMinimap() {
    if (!mctx) return;
    const mw = minimapEl.width, mh = minimapEl.height;
    mctx.clearRect(0, 0, mw, mh);
    mctx.fillStyle = 'rgba(7,12,26,0.9)'; mctx.fillRect(0, 0, mw, mh);
    const pad = 8, sx = (mw - pad * 2) / worldW, sy = (mh - pad * 2) / worldH;
    for (const c of clusters) {
      mctx.fillStyle = selectedIds.has(c.id) || focusedId === c.id ? '#fff' : c.color;
      mctx.fillRect(pad + (c.cx - bounds.minX) * sx - 1.5, pad + (c.cy - bounds.minY) * sy - 1.5, 3, 3);
    }
    const vx0 = pad + (toWorldX(0) - bounds.minX) * sx, vy0 = pad + (toWorldY(0) - bounds.minY) * sy;
    const vx1 = pad + (toWorldX(vw) - bounds.minX) * sx, vy1 = pad + (toWorldY(vh) - bounds.minY) * sy;
    mctx.strokeStyle = '#38bdf8'; mctx.lineWidth = 1.2;
    mctx.strokeRect(vx0, vy0, Math.max(4, vx1 - vx0), Math.max(4, vy1 - vy0));
  }

  function renderFrame() {
    const t0 = performance.now();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.drawImage(bgCanvas, 0, 0, vw, vh);
    const vMinX = toWorldX(0), vMaxX = toWorldX(vw), vMinY = toWorldY(0), vMaxY = toWorldY(vh);
    const visClusters = [];
    let visPool = 0;
    for (const c of clusters) {
      if (c.maxX < vMinX || c.minX > vMaxX || c.maxY < vMinY || c.minY > vMaxY) continue;
      visClusters.push(c); visPool += c.count;
    }
    const budget = cam.scale < 0.85 ? Math.round(2400 + cam.scale * 1800) : Math.min(20000, Math.round(4500 + cam.scale * 2200));
    const step = Math.max(1, Math.ceil(visPool / budget));
    const ptSize = cam.scale > 3 ? 2 : cam.scale > 1.2 ? 1.5 : 1.15;
    visitedPoints = 0; visibleRendered = 0;

    for (const c of visClusters) {
      ctx.fillStyle = selectedIds.has(c.id) || focusedId === c.id ? '#f8fafc' : c.color;
      ctx.globalAlpha = selectedIds.size && !selectedIds.has(c.id) && focusedId !== c.id ? 0.38 : 0.78;
      for (let i = c.start; i < c.end; i += step) {
        visitedPoints++;
        if(samplePoint(i, c, px, py)) materializedPoints++;
        const x = px[i], y = py[i];
        if (x < vMinX || x > vMaxX || y < vMinY || y > vMaxY) continue;
        ctx.fillRect(toScreenX(x), toScreenY(y), ptSize, ptSize);
        visibleRendered++;
      }
    }
    ctx.globalAlpha = 1;

    // Actual graph identities and edges only: never assign fake edges to scale-fixture points.
    visibleRealNodes=0;
    if(cam.scale>=1.5){ctx.strokeStyle='rgba(195,230,255,.30)';ctx.lineWidth=1;for(const e of edges){const a=nodeById.get(e.from),b=nodeById.get(e.to);if(!a||!b)continue;if(Math.max(a.x,b.x)<vMinX||Math.min(a.x,b.x)>vMaxX||Math.max(a.y,b.y)<vMinY||Math.min(a.y,b.y)>vMaxY)continue;ctx.beginPath();ctx.moveTo(toScreenX(a.x),toScreenY(a.y));ctx.lineTo(toScreenX(b.x),toScreenY(b.y));ctx.stroke();}}
    for (const n of realNodes) {
      const picked=selectedIds.has(n.id)||focusedId===n.id;
      const sx=toScreenX(n.x),sy=toScreenY(n.y);if(sx<0||sx>vw||sy<0||sy>vh||(!picked&&cam.scale<1.5))continue;
      visibleRealNodes++;ctx.fillStyle=picked?'#fbbf24':'#ffffff';ctx.beginPath();ctx.arc(sx,sy,picked?5:2.5,0,Math.PI*2);ctx.fill();if(picked){ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.stroke();}
    }

    // Prioritized cluster labels with exact bbox collision rejection
    const sorted = visClusters.slice().sort((a, b) => {
      const pa = (focusedId === a.id ? 4 : 0) + (selectedIds.has(a.id) ? 2 : 0);
      const pb = (focusedId === b.id ? 4 : 0) + (selectedIds.has(b.id) ? 2 : 0);
      return pb - pa || (b.actualCount || b.count) - (a.actualCount || a.count);
    });
    const placed = [];
    ctx.font = '600 12px system-ui, -apple-system, sans-serif';
    ctx.textBaseline = 'middle'; ctx.textAlign = 'center';
    for (const c of sorted) {
      const sx = toScreenX(c.cx), sy = toScreenY(c.cy);
      if (sx < 0 || sx > vw || sy < (vw<640?128:80) || sy > vh - 16) continue;
      const label = c.actualCount ? `${c.label} (${c.actualCount})` : c.label;
      const tw = ctx.measureText(label).width + 12, th = 20;
      const box = { x: sx - tw / 2, y: sy - th / 2, w: tw, h: th };
      if (box.x<2||box.x+box.w>vw-2||placed.some(b => boxesOverlap(box, b))) continue;
      placed.push(box);
      const hi = focusedId === c.id || selectedIds.has(c.id);
      ctx.fillStyle = hi ? 'rgba(56,189,248,0.92)' : 'rgba(15,23,42,0.82)';
      ctx.fillRect(box.x, box.y, box.w, box.h);
      ctx.strokeStyle = hi ? '#f8fafc' : 'rgba(148,163,184,0.4)'; ctx.lineWidth = 1;
      ctx.strokeRect(box.x, box.y, box.w, box.h);
      ctx.fillStyle = hi ? '#050814' : '#f1f5f9';
      ctx.fillText(label, sx, sy);
    }
    const focusNode=nodeById.get(focusedId);if(focusNode){const sx=toScreenX(focusNode.x),sy=toScreenY(focusNode.y)+15;const label=focusNode.id;const tw=Math.min(vw-6,ctx.measureText(label).width+12),box={x:sx-tw/2,y:sy,w:tw,h:20};if(box.x>=2&&box.x+box.w<=vw-2&&box.y>44&&box.y+20<vh&&!placed.some(b=>boxesOverlap(b,box))){placed.push(box);ctx.fillStyle='#152433';ctx.fillRect(box.x,box.y,box.w,box.h);ctx.fillStyle='#ffe28a';ctx.fillText(label,sx,sy+10,tw-8);}}
    labelsDrawn = placed.length;
    if(recoveryEl) recoveryEl.hidden=visibleRendered!==0||visibleRealNodes!==0;
    let ov = 0;
    for (let i = 0; i < placed.length; i++) for (let j = i + 1; j < placed.length; j++) if (boxesOverlap(placed[i], placed[j])) ov++;
    labelOverlap = ov;
    drawMinimap();
    drawMs = Number((performance.now() - t0).toFixed(2));
    if (hudEl) {
      hudEl.textContent = `Fixture: 100K synthetic pts | Actual nodes: ${sourceNodes} | Clusters: ${clusters.length} | Scale: ${cam.scale.toFixed(2)}x | Drawn: ${visibleRendered}/${visitedPoints} | Labels: ${labelsDrawn} | ${drawMs}ms | FPS: ${fps ?? '--'}`;
    }
  }

  function tick(now) {
    rafId = 0;
    if (!active || destroyed) return;
    const dt = lastFrameTs ? now - lastFrameTs : 0;
    fps = frameCount >= 1 && dt > 0 && dt < 500 ? Math.round(1000 / dt) : null;
    lastFrameTs = now;
    let moving = false;
    if (reducedMotion()) {
      cam.x = target.x; cam.y = target.y; cam.scale = target.scale; zoomAnchor = null;
    } else {
      const ds = target.scale - cam.scale;
      if (zoomAnchor && Math.abs(ds) > 1e-4) {
        cam.scale += ds * 0.24;
        cam.x = zoomAnchor.wx - (zoomAnchor.sx - vw / 2) / cam.scale;
        cam.y = zoomAnchor.wy - (zoomAnchor.sy - vh / 2) / cam.scale;
        moving = true;
      } else {
        zoomAnchor = null;
        const dx = target.x - cam.x, dy = target.y - cam.y;
        if (Math.abs(dx) > 0.05 || Math.abs(dy) > 0.05 || Math.abs(ds) > 1e-4) {
          cam.x += dx * 0.24; cam.y += dy * 0.24; cam.scale += ds * 0.24; moving = true;
        } else { cam.x = target.x; cam.y = target.y; cam.scale = target.scale; }
      }
    }
    frameCount++; dirty = false; if(!moving) fps=null;renderFrame();
    if (moving || dirty) rafId = requestAnimationFrame(tick);
  }

  function nearestCluster(sx, sy) {
    const wx = toWorldX(sx), wy = toWorldY(sy);
    let best = null, bestD = Infinity;
    for (const c of clusters) {
      const d = Math.hypot(wx - c.cx, wy - c.cy);
      if (d <= Math.max(c.radius * 1.15, 36 / cam.scale) && d < bestD) { best = c; bestD = d; }
    }
    return best;
  }

  const onWheel = e => {
    e.preventDefault();
    resize();const r = canvasEl.getBoundingClientRect();
    zoomAt(Math.exp(-e.deltaY * 0.0016), e.clientX - r.left, e.clientY - r.top);
  };
  const onPointerDown = e => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    resize();canvasEl.setPointerCapture?.(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    zoomAnchor = null;
    if (pointers.size === 1) {
      dragState = { id: e.pointerId, x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, moved: false };
      pinchState = null;
    } else if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const r = canvasEl.getBoundingClientRect();
      const mx = (a.x + b.x) / 2 - r.left, my = (a.y + b.y) / 2 - r.top;
      pinchState = { dist: Math.hypot(a.x - b.x, a.y - b.y) || 1, scale: cam.scale, wx: toWorldX(mx), wy: toWorldY(my) };
      dragState = null;
    }
  };
  const onPointerMove = e => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinchState && pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const r = canvasEl.getBoundingClientRect();
      const mx = (a.x + b.x) / 2 - r.left, my = (a.y + b.y) / 2 - r.top;
      const nextScale = Math.max(fitScale() * 0.45, Math.min(24, pinchState.scale * ((Math.hypot(a.x - b.x, a.y - b.y) || 1) / pinchState.dist)));
      target.scale = cam.scale = nextScale;
      target.x = cam.x = pinchState.wx - (mx - vw / 2) / nextScale;
      target.y = cam.y = pinchState.wy - (my - vh / 2) / nextScale;
      clampTarget(); cam.x=target.x;cam.y=target.y;requestRender();
    } else if (dragState && dragState.id === e.pointerId) {
      const dx = e.clientX - dragState.x, dy = e.clientY - dragState.y;
      if (Math.hypot(e.clientX - dragState.startX, e.clientY - dragState.startY) > 5) dragState.moved = true;
      dragState.x = e.clientX; dragState.y = e.clientY;
      target.x = cam.x = cam.x - dx / cam.scale;
      target.y = cam.y = cam.y - dy / cam.scale;
      clampTarget();cam.x=target.x;cam.y=target.y;requestRender();
    }
  };
  const onPointerUp = e => {
    const wasClick = e.type!=='pointercancel' && dragState && dragState.id === e.pointerId && !dragState.moved;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinchState = null;
    if (dragState?.id === e.pointerId) dragState = null;
    if (wasClick) {
      const r = canvasEl.getBoundingClientRect();
      const sx = e.clientX - r.left, sy = e.clientY - r.top, now = performance.now();
      const hit = nearestCluster(sx, sy);
      if (now - lastTap.t < 320 && Math.hypot(sx - lastTap.x, sy - lastTap.y) < 18) {
        if (hit) focus(hit.id);
        lastTap.t = 0;
      } else {
        lastTap = { t: now, x: sx, y: sy };
        if (hit) setSelection([hit.id]);
      }
    }
  };
  const onKeyDown = e => {
    if (e.target === searchEl) return;
    if (e.key === '/') { e.preventDefault(); searchEl?.focus(); }
    else if (e.key === 'Escape') { reset(); if (resultsEl) resultsEl.hidden = true; }
    else if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomAt(1.35, vw / 2, vh / 2); }
    else if (e.key === '-' || e.key === '_') { e.preventDefault(); zoomAt(1 / 1.35, vw / 2, vh / 2); }
    else if (e.key === 'Home') { e.preventDefault(); reset(); }
    else if (e.key.startsWith('Arrow')) {
      e.preventDefault(); const step = 80 / cam.scale; zoomAnchor = null;
      if (e.key === 'ArrowLeft') target.x -= step; if (e.key === 'ArrowRight') target.x += step;
      if (e.key === 'ArrowUp') target.y -= step; if (e.key === 'ArrowDown') target.y += step;
      clampTarget(); if (reducedMotion()) { cam.x = target.x; cam.y = target.y; } requestRender();
    }
  };

  canvasEl.tabIndex = 0;
  canvasEl.setAttribute('role', 'application');
  canvasEl.setAttribute('aria-label', 'NOL-EATER 100K LOD Canvas Viewer');
  canvasEl.classList.add('nol-lod-canvas');
  canvasEl.addEventListener('wheel', onWheel, { passive: false });
  canvasEl.addEventListener('pointerdown', onPointerDown);
  canvasEl.addEventListener('pointermove', onPointerMove);
  canvasEl.addEventListener('pointerup', onPointerUp);
  canvasEl.addEventListener('pointercancel', onPointerUp);
  canvasEl.addEventListener('keydown', onKeyDown);
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
  if (ro) {ro.observe(canvasEl);if(parent)ro.observe(parent);}
  resize(); reset();

  return {
    start() { if (destroyed) return; active = true; resize(); if(!hasStarted){hasStarted=true;reset();} requestRender(); },
    stop() { active = false; if (rafId) { cancelAnimationFrame(rafId); rafId = 0; } fps = null; },
    zoomIn() { zoomAt(1.35, vw / 2, vh / 2); },
    zoomOut() { zoomAt(1 / 1.35, vw / 2, vh / 2); },
    reset,
    focus,
    setSelection,
    getCamera() { return { x: cam.x, y: cam.y, scale: cam.scale }; },
    getStats() {
      return {
        drawMs, totalNodes: TOTAL_POINTS, pointCount: TOTAL_POINTS, clusters: clusters.length,
        scale: cam.scale, fps: active && frameCount >= 2 ? fps : null, labelsDrawn,
        visibleRendered, visitedPoints, materializedPoints, active, frameCount, sourceNodes, visibleRealNodes,
        camera: { x: cam.x, y: cam.y, scale: cam.scale }, labelOverlap
      };
    },
    destroy() {
      destroyed = true; active = false;
      if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
      ro?.disconnect();
      canvasEl.removeEventListener('wheel', onWheel);
      canvasEl.removeEventListener('pointerdown', onPointerDown);
      canvasEl.removeEventListener('pointermove', onPointerMove);
      canvasEl.removeEventListener('pointerup', onPointerUp);
      canvasEl.removeEventListener('pointercancel', onPointerUp);
      canvasEl.removeEventListener('keydown', onKeyDown);
      toolbarEl?.remove(); minimapEl?.remove(); recoveryEl?.remove();
    }
  };
}
