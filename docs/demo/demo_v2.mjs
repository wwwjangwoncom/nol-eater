import { composeUniverse } from './vendor/radial_unified_layout.mjs';
import { RegistryLodIndex, registrySnapshot, viewDelta, sha } from './vendor/registry_lod_sync.mjs';
import { createLiveRunner, NODE_CATALOG } from './live_runner.mjs';
import { createCompareSimulator } from './compare_sim.mjs';
import { createLod100kViewer } from './lod_100k_canvas.mjs';
import { createCommandPalette } from './command_palette.mjs';
import { createWorkspaceEditor } from './workspace_editor.mjs';
import { createWorkspaceIntro } from './workspace_intro.mjs';
import { applyI18n } from '../i18n.mjs';

const $ = id => document.getElementById(id);
const svg = $('graph');
const NS = 'http://www.w3.org/2000/svg';

function el(name, attrs = {}, text = null) {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== null) e.textContent = text;
  return e;
}

async function readSealed(path) {
  const r = await fetch(path, { cache: 'no-store' });
  if (!r.ok) throw Error('Failed to load ' + path);
  const m = await r.json();
  const { result_sha256, ...value } = m;
  if (sha(value) !== result_sha256 || value.extra_llm_calls !== 0 || value.external_actions !== 0) {
    throw Error('Sealed manifest integrity mismatch: ' + path);
  }
  return m;
}

const [fixture, modelManifest, resourceManifest] = await Promise.all([
  fetch('./data/registry_preview_fixture.json', { cache: 'no-store' }).then(r => { if(!r.ok) throw Error('Failed to load registry fixture'); return r.json(); }),
  readSealed('./data/model_manifest.json'),
  readSealed('./data/resource_manifest.json'),
]);
const raw = registrySnapshot(fixture.registry);
const plugin = fixture.plugin;

const unified = composeUniverse(raw, modelManifest, plugin.snapshot, resourceManifest);
const { snapshot: registryGraph, metadata, domains, universe, modelIds } = unified;
const registryIndex = new RegistryLodIndex(registryGraph);
// Optional native domain navigation mirrors actual registry domains, without
// enlarging overlapping zoomed-out SVG targets or changing camera geometry.
const domainAccess=document.createElement('details');domainAccess.className='domain-access-actions';
const domainSummary=document.createElement('summary');domainSummary.textContent='Choose constellation / 별자리 선택';domainAccess.append(domainSummary);
const domainLabel=document.createElement('label');domainLabel.textContent='Domain / 별자리';
const domainSelect=document.createElement('select');domainSelect.setAttribute('aria-label','Domain / 별자리');
for(const domain of domains){const option=document.createElement('option');option.value=domain.id;option.textContent=domain.group;domainSelect.append(option)}
domainLabel.append(domainSelect);domainAccess.append(domainLabel);
const domainGo=document.createElement('button');domainGo.type='button';domainGo.textContent='Open domain / 열기';domainGo.addEventListener('click',()=>{const d=domains.find(x=>x.id===domainSelect.value);if(d)enterDomain(d)});domainAccess.append(domainGo);
document.querySelector('.inspector-head')?.after(domainAccess);

const near = (n, r = 180) => ({
  minX: Math.floor(n.x - r), maxX: Math.ceil(n.x + r),
  minY: Math.floor(n.y - r * 0.68), maxY: Math.ceil(n.y + r * 0.68),
  minZ: -80, maxZ: 80
});

function memberBounds(ids, pad = 60) {
  const ns = ids.map(id => registryIndex.nodes.get(id)).filter(Boolean);
  return {
    minX: Math.min(...ns.map(n => n.x)) - pad,
    maxX: Math.max(...ns.map(n => n.x)) + pad,
    minY: Math.min(...ns.map(n => n.y)) - pad,
    maxY: Math.max(...ns.map(n => n.y)) + pad,
    minZ: -80, maxZ: 80
  };
}

const pluginBounds = memberBounds(plugin.snapshot.nodes.map(n => n.id));
const modelDomain = domains.find(g => g.members.some(id => modelIds.includes(id)));
const agentDomain = domains.find(g => g.group === 'agent') || domains[0];
const resourceDomain = domains.find(g => g.group === 'resource drive') || domains.find(g => g.group.startsWith('resource'));

let workspaceEditor=null;
let activeMode = 'universe'; // universe | wire | compare | lod100k
let lang = 'en';
let highContrast = false;
let zoom = 0.2;
let bounds = universe;
let selected = [];
let overview = true;
let current = null;
let scene = null;
let lastQueryMs = 0;
let activeDomain = null;
let lastInspectorJson = {};
let view = [universe.minX, universe.minY, universe.maxX - universe.minX, universe.maxY - universe.minY];
let animation = 0;
let animating = false;

const base = el('g', { id: 'baseLayer' });
const edges = el('g', { id: 'edgeLayer' });
const nodes = el('g', { id: 'nodeLayer' });
const overviewCaptions=el('g',{id:'overviewCaptionLayer'});
svg.append(base, edges, nodes, overviewCaptions);
const dom = new Map();
const edgedom = new Map();

function setActiveButton(id) {
  for (const b of document.querySelectorAll('.nav-btn')) {
    b.classList.toggle('active', b.id === id);
  }
}

function setMode(mode) {
  if(mode!=='wire')delete document.body.dataset.guidedRepair;
  activeMode = mode; if(mode!=='wire')workspaceEditor?.deactivate();
  domainAccess.hidden=mode!=='universe';
  $('graph').style.display = mode === 'universe' ? 'block' : 'none';
  $('wireView').hidden = mode !== 'wire';
  $('compareView').hidden = mode !== 'compare';
  $('lod100kView').hidden = mode !== 'lod100k';
  const globalZoom=document.querySelector('.zoom-controls');if(globalZoom)globalZoom.hidden=mode==='lod100k';$('stageLegend').hidden=mode==='lod100k';
  if (mode === 'lod100k') ensureLod100k().start();
  else lod100kInstance?.stop();

  if (mode === 'wire') {
    $('stageBadge').textContent = 'LIVE WIRE LAB | LOCAL WORKSPACE';
    $('stageLegend').textContent = lang==='kr' ? '입력·출력 포트 중 어느 쪽부터 눌러도 됩니다.' : 'Click either port first; choose its matching partner.';
    workspaceEditor?.activate();
  } else if (mode === 'compare') {
    $('stageBadge').textContent = 'BEFORE VS AFTER · SIMULATOR';
    $('stageLegend').textContent = 'Simultaneous playback of Standard AI rewrite vs NOL-EATER locked reuse';
  } else if (mode === 'lod100k') {
    $('stageBadge').textContent = '100,000-NODE CANVAS LOD';
    $('stageLegend').textContent = 'Scroll or use +/− to zoom from constellation clusters into leaf stars';
  }
  if (window.demoState) window.demoState.active_mode = mode;
}

function camera(target, duration = 460) {
  const start = [...view];
  const t0 = performance.now();
  const seq = ++animation;
  animating = true;
  overviewCaptions.setAttribute('display','none');
  function step(t) {
    if (seq !== animation) return;
    const u = Math.min(1, (t - t0) / duration);
    const e = u * u * (3 - 2 * u);
    view = start.map((v, i) => v + (target[i] - v) * e);
    svg.setAttribute('viewBox', view.join(' '));
    if (u < 1) requestAnimationFrame(step);
    else {
      animating = false;
      if (window.demoState) window.demoState.animation_state = 'settled';
      layoutOverviewCaptions();
    }
  }
  requestAnimationFrame(step);
}

const cameraBox = b => [b.minX, b.minY, b.maxX - b.minX, b.maxY - b.minY];

function clearScene() {
  base.replaceChildren();
  edges.replaceChildren();
  nodes.replaceChildren();
  overviewCaptions.replaceChildren();
  dom.clear();
  edgedom.clear();
  current = null;
}

function overviewScene() {
  clearScene();
  const cx = Math.round((universe.minX + universe.maxX) / 2);
  const cy = Math.round((universe.minY + universe.maxY) / 2);
  const orbitX = (universe.maxX - universe.minX) * 0.42;
  const orbitY = (universe.maxY - universe.minY) * 0.42;
  base.append(
    el('ellipse', { class: 'orbit', cx, cy, rx: orbitX, ry: orbitY }),
    el('ellipse', { class: 'orbit', cx, cy, rx: orbitX * 0.55, ry: orbitY * 0.55 })
  );
  for (const g of domains) {
    base.append(el('line', { class: 'containment', x1: cx, y1: cy, x2: g.x, y2: g.y, 'data-relation': 'visual-containment' }));
  }
  const hub = el('g', { class: 'hub' });
  hub.append(
    el('title', {}, 'NOL: ' + registryGraph.nodes.length + ' source nodes'),
    el('circle', { cx, cy, r: 72 })
  );
  addOverviewCaption('NOL', cx, cy, null);
  base.append(hub);
  for (const g of domains) {
    const d = el('g', {
      class: 'domain',
      'data-domain-id': g.id,
      'aria-label': g.group,
      transform: `translate(${g.x} ${g.y})`,
      role: 'button',
      tabindex: 0
    });
    const shortName = g.group.length > 15 ? g.group.slice(0, 15).toUpperCase() + '...' : g.group.toUpperCase();
    d.append(
      el('title', {}, g.group + ': ' + g.count + ' nodes'),
      el('rect', { x: -66, y: -26, width: 132, height: 52, 'data-overview-label': 'true' })
    );
    d.addEventListener('click', () => enterDomain(g));
    d.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); enterDomain(g); } });
    nodes.append(d);
    addOverviewCaption(shortName,g.x,g.y,g);
  }
}

function addOverviewCaption(name,x,y,domain) {
  const g=el('g',{class:'overview-caption','aria-hidden':'true','data-x':x,'data-y':y,'data-caption-id':domain?.id??'hub'});
  g.append(el('rect',{class:'overview-caption-plate'}),el('text',{class:'overview-caption-name',x:0,y:0},name));
  if(domain){g.classList.add('overview-caption-action');g.addEventListener('click',()=>enterDomain(domain))}
  overviewCaptions.append(g);
}

// 38 overview clusters only. No computation on detail/LOD mode or animation frames.
// Size labels in actual screen CSS pixels, paint them above links and shapes, and
// cull collisions instead of shrinking text to unreadable tiny glyphs. The original
// shape role/button and native domain chooser retain every ID and keyboard route.
function layoutOverviewCaptions() {
  if(!overview||scene!=='overview'||activeMode!=='universe'||animating)return;
  const m=svg.getScreenCTM(),area=svg.getBoundingClientRect();
  if(!m||m.a<=0||Math.abs(m.b)>1e-6||Math.abs(m.c)>1e-6||area.width<=0||area.height<=0)return;
  const scale=m.a, px=12, padX=4, padY=3, gap=3;
  overviewCaptions.removeAttribute('display');
  const labels=[...overviewCaptions.children];
  const obstacles=[...nodes.querySelectorAll('.domain')].map(d=>({id:d.dataset.domainId,r:d.getBoundingClientRect()}));
  const placed=[];
  const intersects=(a,b,p=0)=>a.left<b.right+p&&a.right>b.left-p&&a.top<b.bottom+p&&a.bottom>b.top-p;
  // Read back all exact text bounds only after writing the font sizes.
  for(const g of labels){g.removeAttribute('display');g.querySelector('text').style.fontSize=(px/scale)+'px';}
  const measured=labels.map(g=>({g,b:g.querySelector('text').getBBox()}));
  for(const {g,b} of measured){
    const id=g.dataset.captionId,x=Number(g.dataset.x),y=Number(g.dataset.y);
    // Center text geometry, including font ascenders/descenders, on its anchor.
    const bx=b.x*scale,by=b.y*scale,w=b.width*scale,h=b.height*scale;
    const origin=new DOMPoint(x,y).matrixTransform(m);
    const offsets=id==='hub'?[[0,0]]:[[0,0],[0,-20],[0,20],[0,-36],[0,36],[-24,-17],[24,-17],[-24,17],[24,17]];
    let picked=null;
    for(const [dx,dy] of offsets){
      const r={left:origin.x+dx-w/2-padX,right:origin.x+dx+w/2+padX,
               top:origin.y+dy-h/2-padY,bottom:origin.y+dy+h/2+padY};
      if(r.left<area.left+gap||r.right>area.right-gap||r.top<area.top+gap||r.bottom>area.bottom-gap)continue;
      if(placed.some(q=>intersects(r,q,gap)))continue;
      if(id!=='hub'&&obstacles.some(q=>q.id!==id&&intersects(r,q.r,1)))continue;
      picked={r,dx,dy};break;
    }
    if(!picked){g.setAttribute('display','none');continue}
    const {r,dx,dy}=picked;
    const tx=x+(dx-bx-w/2)/scale,ty=y+(dy-by-h/2)/scale;
    g.setAttribute('transform',`translate(${tx} ${ty})`);
    const plate=g.querySelector('rect');
    plate.setAttribute('x',String(b.x-padX/scale));plate.setAttribute('y',String(b.y-padY/scale));
    plate.setAttribute('width',String(b.width+2*padX/scale));plate.setAttribute('height',String(b.height+2*padY/scale));
    placed.push(r);
  }
}
let overviewResizePending=false;
const overviewResize=new ResizeObserver(()=>{
  if(overviewResizePending)return;
  overviewResizePending=true;requestAnimationFrame(()=>{overviewResizePending=false;layoutOverviewCaptions()});
});
overviewResize.observe(svg);

function setInspectorPayload(title, statusText, role, shaVal, timeMs, countVal, jsonObj) {
  $('feature').textContent = title;
  $('status').textContent = statusText;
  $('kpiRole').textContent = role;
  const live=role==='live_pipeline'||role==='trace_localize';
  document.querySelector('[data-i18n=shaLabel]').textContent=live?(lang==='kr'?'실행 SHA-256':'LIVE EXECUTION SHA-256'):(lang==='kr'?'기록된 SHA-256':'RECORDED SHA-256');
  $('kpiSha').textContent = shaVal;
  $('kpiTime').textContent = typeof timeMs === 'number' ? timeMs.toFixed(2) + ' ms' : String(timeMs);
  $('kpiLlm').textContent = '0';
  if (countVal !== undefined) $('kpiCount').textContent = String(countVal);
  lastInspectorJson = jsonObj || { title, role, sha256: shaVal, runtime_llm_calls: 0 };
  if (jsonObj) {
    $('metaSection').hidden = false;
    $('metaPre').textContent = JSON.stringify(jsonObj, null, 2);
  } else {
    $('metaSection').hidden = true;
  }
}

function setDetails() {
  const item = current?.inspector?.[0];
  if (!item) {
    if (!overview && current?.items?.some(x => plugin.snapshot.nodes.some(n => n.id === x.id))) {
      setInspectorPayload(
        'Connect & Run · Local Fixture',
        'Two verified local CLI tools connected by a single recorded execution receipt. Click either node to inspect its SHA-256.',
        'plugin_pair',
        plugin.receipt.manifest_sha256,
        lastQueryMs,
        window.demoState?.count ?? 2,
        null
      );
      return;
    }
    if (overview) {
      setInspectorPayload(
        'One universe. 135 nodes.',
        `${registryGraph.nodes.length} verified nodes across ${domains.length} semantic constellations (${modelIds.length} AI models, ${resourceManifest.lod_snapshot.nodes.length} redacted resources, ${plugin.snapshot.nodes.length} plugin fixtures). Click any constellation to zoom in.`,
        'constellations',
        current?.view_sha256 || '—',
        lastQueryMs,
        registryGraph.nodes.length,
        null
      );
    } else {
      setInspectorPayload(
        activeDomain ? activeDomain.group : 'Explore functions',
        'Click any node in this constellation to inspect its recorded SHA-256, measured query latency, and runtime LLM 0 proof.',
        'domain_detail',
        current?.view_sha256 || '—',
        lastQueryMs,
        window.demoState?.count ?? 0,
        null
      );
    }
    return;
  }

  const meta = metadata[item.id];
  const recSha = item.source_sha256 || meta?.evidence_sha256 || current.view_sha256;
  if (meta) {
    setInspectorPayload(
      meta.id || meta.label || item.label,
      `Verified ${meta.kind} record in ${item.group || activeDomain?.group || 'universe'} · runtime LLM 0.`,
      meta.kind || 'metadata',
      recSha,
      lastQueryMs,
      window.demoState?.count,
      {
        id: item.id, label: item.label, role: meta.kind, provider: meta.provider || null,
        status: meta.status || meta.evidence_status || 'recorded', source_sha256: recSha,
        query_ms: Number(lastQueryMs.toFixed(3)), runtime_llm_calls: 0
      }
    );
    return;
  }

  setInspectorPayload(
    item.detail?.function_name || item.label,
    `Registered NOL node in domain "${item.group}" · deterministic SHA-256 receipt · runtime LLM 0.`,
    item.pin_scope || 'registry',
    item.source_sha256,
    lastQueryMs,
    window.demoState?.count,
    {
      id: item.id, group: item.group, pin_scope: item.pin_scope, source_sha256: item.source_sha256,
      ports: item.detail?.ports || {}, query_ms: Number(lastQueryMs.toFixed(3)), runtime_llm_calls: 0
    }
  );
}

function leaf(item) {
  let g = dom.get(item.id);
  if (!g) {
    g = el('g', { class: item.kind === 'leaf' ? 'leaf-node' : 'tile', 'data-id': item.id, 'data-kind': item.kind });
    if (item.kind === 'leaf') {
      g.dataset.role = metadata[item.id]?.kind || 'registry';
      g.append(
        el('title', {}, item.label),
        el('line', { class: 'label-leader', hidden: '' }),
        el('circle', { r: 17 }),
        el('text', { x: 0, y: 34, 'data-leaf-label': 'true' }, item.label)
      );
      g.addEventListener('click', () => {
        selected = [g.__item.id];
        render(false);
        setDetails();
      });
    } else {
      g.append(el('rect', { x: -50, y: -20, width: 100, height: 40 }), el('text', { y: 5 }, item.label));
      g.addEventListener('click', () => {
        zoom = 1.8;
        bounds = near(g.__item, 140);
        render(true);
        setDetails();
      });
    }
    nodes.append(g);
    dom.set(item.id, g);
  }
  g.__item = item;
  g.setAttribute('transform', `translate(${item.x} ${item.y})`);
  g.dataset.selected = String(selected.includes(item.id));
}

function layoutLeafLabels(items) {
  const leaves = items.filter(x => x.kind === 'leaf').map(x => ({ item: x, g: dom.get(x.id) })).filter(x => x.g);
  if (leaves.length <= 1) {
    for (const { g } of leaves) {
      const t = g.querySelector('text[data-leaf-label]');
      const l = g.querySelector('.label-leader');
      if (t) { t.setAttribute('x', '0'); t.setAttribute('y', '34'); t.style.textAnchor = 'middle'; }
      if (l) l.setAttribute('hidden', '');
    }
    return null;
  }
  if (leaves.length === 2) {
    const defs = leaves.map(({ item, g }) => {
      const t = g.querySelector('text[data-leaf-label]');
      const l = g.querySelector('.label-leader');
      t.setAttribute('x', '0'); t.setAttribute('y', '34'); t.style.textAnchor = 'middle';
      if (l) l.setAttribute('hidden', '');
      const bb = t.getBBox();
      const w = bb.width || item.label.length * 7.8;
      const h = bb.height || 16;
      return { x1: item.x - w / 2, y1: item.y + 34 - h * 0.8, x2: item.x + w / 2, y2: item.y + 34 + h * 0.25 };
    });
    const [a, b] = defs;
    if (!(a.x1 < b.x2 + 12 && a.x2 > b.x1 - 12 && a.y1 < b.y2 + 7 && a.y2 > b.y1 - 7)) {
      const minX = Math.min(leaves[0].item.x - 22, leaves[1].item.x - 22, a.x1, b.x1);
      const maxX = Math.max(leaves[0].item.x + 22, leaves[1].item.x + 22, a.x2, b.x2);
      const minY = Math.min(leaves[0].item.y - 22, leaves[1].item.y - 22, a.y1, b.y1);
      const maxY = Math.max(leaves[0].item.y + 22, leaves[1].item.y + 22, a.y2, b.y2);
      const pad = 54;
      return [Math.floor(minX - pad), Math.floor(minY - pad), Math.ceil(maxX - minX + pad * 2), Math.ceil(maxY - minY + pad * 2)];
    }
  }

  const prov = leaves.find(x => metadata[x.item.id]?.kind === 'provider');
  const cx = prov ? prov.item.x : leaves.reduce((s, x) => s + x.item.x, 0) / leaves.length;
  const cy = prov ? prov.item.y : leaves.reduce((s, x) => s + x.item.y, 0) / leaves.length;
  const maxR = Math.max(1, ...leaves.map(x => Math.hypot(x.item.x - cx, x.item.y - cy)));
  const circles = leaves.map(({ item }) => ({ x1: item.x - 21, y1: item.y - 21, x2: item.x + 21, y2: item.y + 21 }));
  const placed = [];
  const hit = (b, boxes, px = 14, py = 8) => boxes.some(o => b.x1 < o.x2 + px && b.x2 > o.x1 - px && b.y1 < o.y2 + py && b.y2 > o.y1 - py);

  const order = [...leaves].sort((a, b) => {
    const da = Math.hypot(a.item.x - cx, a.item.y - cy);
    const db = Math.hypot(b.item.x - cx, b.item.y - cy);
    if (da < 10 && db >= 10) return -1;
    if (db < 10 && da >= 10) return 1;
    if (Math.abs(da - db) > 30) return db - da;
    return Math.atan2(a.item.y - cy, a.item.x - cx) - Math.atan2(b.item.y - cy, b.item.x - cx);
  });

  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  const expand = (x1, y1, x2, y2) => {
    minX = Math.min(minX, x1); maxX = Math.max(maxX, x2);
    minY = Math.min(minY, y1); maxY = Math.max(maxY, y2);
  };
  for (const { item } of leaves) expand(item.x - 22, item.y - 22, item.x + 22, item.y + 22);

  for (const { item, g } of order) {
    const t = g.querySelector('text[data-leaf-label]');
    const l = g.querySelector('.label-leader');
    if (!t) continue;
    t.setAttribute('x', '0'); t.setAttribute('y', '0'); t.style.textAnchor = 'start';
    const bb = t.getBBox();
    const w = bb.width || item.label.length * 7.8;
    const h = bb.height || 16;
    const dx = item.x - cx;
    const dy = item.y - cy;
    const dist = Math.hypot(dx, dy);
    const ang = dist < 10 ? Math.PI / 2 : Math.atan2(dy, dx);
    const cos = Math.cos(ang);
    const sin = Math.sin(ang);

    const makeBox = (lx, ly, anchor) => {
      const gx = item.x + lx;
      const gy = item.y + ly;
      const x1 = anchor === 'start' ? gx : anchor === 'end' ? gx - w : gx - w / 2;
      return { x1, y1: gy - h * 0.8, x2: x1 + w, y2: gy + h * 0.25, lx, ly, anchor };
    };

    const cands = [];
    if (dist < 10) {
      cands.push(makeBox(26, 5, 'start'), makeBox(0, 36, 'middle'), makeBox(0, -26, 'middle'), makeBox(-26, 5, 'end'));
    } else {
      const sideAnchor = cos > 0.22 ? 'start' : cos < -0.22 ? 'end' : 'middle';
      const baseR = sideAnchor === 'middle' ? (sin < 0 ? 28 : 34) : 24;
      cands.push(makeBox(Math.round(cos * baseR), Math.round(sin * baseR + (sideAnchor === 'middle' ? 0 : 4)), sideAnchor));
      for (const step of [22, -22, 44, -44, 66, -66]) cands.push(makeBox(Math.round(cos * (baseR + 8)), Math.round(sin * baseR + step + 4), sideAnchor));
      const outerR = maxR + 50 - dist;
      if (outerR > 30) {
        for (const extra of [0, 28, 56, 86]) {
          for (const da of [0, 0.06, -0.06, 0.12, -0.12]) {
            const a2 = ang + da, c2 = Math.cos(a2), s2 = Math.sin(a2);
            const anc = c2 > 0.18 ? 'start' : c2 < -0.18 ? 'end' : 'middle';
            const rx = Math.round((maxR + 50 + extra) * c2 - dx);
            const ry = Math.round((maxR + 50 + extra) * s2 - dy + (anc === 'middle' ? (s2 < 0 ? -4 : 12) : 4));
            cands.push(makeBox(rx, ry, anc));
          }
        }
      }
      for (let ringStep = 1; ringStep <= 10; ringStep++) {
        const off = baseR + ringStep * 26;
        for (const vy of [0, 24, -24, 48, -48, 72, -72]) cands.push(makeBox(Math.round(cos * off), Math.round(sin * off + vy + 4), sideAnchor));
      }
    }

    let chosen = cands[0];
    for (const c of cands) { if (!hit(c, placed, 14, 8) && !hit(c, circles, 4, 4)) { chosen = c; break; } }
    placed.push(chosen);
    t.setAttribute('x', String(chosen.lx)); t.setAttribute('y', String(chosen.ly)); t.style.textAnchor = chosen.anchor;
    expand(chosen.x1, chosen.y1, chosen.x2, chosen.y2);

    const ld = Math.hypot(chosen.lx, chosen.ly);
    if (l && ld > 36) {
      const u = 19 / ld;
      const ex = chosen.anchor === 'start' ? chosen.lx - 4 : chosen.anchor === 'end' ? chosen.lx + 4 : chosen.lx;
      const ey = chosen.ly - 4;
      l.setAttribute('x1', String(Math.round(chosen.lx * u))); l.setAttribute('y1', String(Math.round(chosen.ly * u)));
      l.setAttribute('x2', String(Math.round(ex))); l.setAttribute('y2', String(Math.round(ey)));
      l.removeAttribute('hidden');
    } else if (l) { l.setAttribute('hidden', ''); }
  }

  const pad = 42;
  return [Math.floor(minX - pad), Math.floor(minY - pad), Math.ceil(maxX - minX + pad * 2), Math.ceil(maxY - minY + pad * 2)];
}

function line(e) {
  let n = edgedom.get(e.id);
  if (!n) {
    n = el('line', { class: 'graph-edge', 'data-edge-id': e.id, 'data-relation': e.kind });
    edges.append(n);
    edgedom.set(e.id, n);
  }
  return n;
}

function render(animate = false) {
  const t = performance.now();
  const next = registryIndex.query({ bounds, zoom, selected_ids: selected });
  lastQueryMs = performance.now() - t;

  if (overview) {
    const covered = next.items.reduce((a, x) => a + x.count, 0);
    if (covered !== registryGraph.nodes.length) throw Error('Overview count mismatch');
    if (scene !== 'overview') overviewScene();
    scene = 'overview';
    delete svg.dataset.activeDomainId;
    current = next;
    $('stageBadge').textContent = `UNIVERSE | ${domains.length} DOMAINS`;
    $('stageLegend').textContent = 'Click any constellation to zoom in · Dashed spokes: visual containment';
    window.demoState = {
      active_mode: activeMode, mode: 'constellations', count: covered, total: next.total_nodes,
      domains: domains.length, selected: null, query_ms: lastQueryMs, runtime_llm_calls: 0,
      animation_state: animating ? 'moving' : 'settled'
    };
    const targetBox = cameraBox(bounds);
    if (animate) { camera(targetBox); window.demoState.animation_state = 'moving'; }
    else if (!animating) { view = targetBox; svg.setAttribute('viewBox', view.join(' ')); layoutOverviewCaptions(); }
  } else {
    if (scene !== 'detail') { clearScene(); scene = 'detail'; }
    const delta = current ? viewDelta(current, next) : { items: { upsert: next.items, remove: [] }, edges: { upsert: next.edges, remove: [] } };
    for (const k of delta.items.remove) { dom.get(k)?.remove(); dom.delete(k); }
    for (const x of delta.items.upsert) leaf(x);
    for (const x of next.items) { const e = dom.get(x.id); if (e) e.dataset.selected = String(selected.includes(x.id)); }
    for (const k of delta.edges.remove) { edgedom.get(k)?.remove(); edgedom.delete(k); }
    const pos = new Map(next.items.map(x => [x.id, x]));
    let edgeCount = 0, execCount = 0;
    for (const e of next.edges) {
      const a = pos.get(e.from), b = pos.get(e.to);
      if (!a || !b) continue;
      const n = line(e);
      n.setAttribute('x1', a.x); n.setAttribute('y1', a.y); n.setAttribute('x2', b.x); n.setAttribute('y2', b.y);
      edgeCount++;
      if (!['catalog_contains', 'CONTAINS_REFERENCE'].includes(e.kind)) execCount++;
    }
    const framedBox = layoutLeafLabels(next.items);
    svg.dataset.activeDomainId=activeDomain?.id??'';
    current = next;
    $('stageBadge').textContent = execCount > 0 ? 'CONNECT & RUN · VERIFIED FIXTURE' : (activeDomain ? `DOMAIN · ${activeDomain.group.toUpperCase()}` : 'DOMAIN · REAL NODES');
    $('stageLegend').textContent = 'Click any node to inspect its SHA-256 · Scroll or use +/− to zoom';
    window.demoState = {
      active_mode: activeMode, mode: next.mode, count: next.items.reduce((a, x) => a + (x.count || 1), 0),
      total: next.total_nodes, edges: edgeCount, selected: next.inspector[0]?.id ?? null,
      query_ms: lastQueryMs, runtime_llm_calls: 0, animation_state: animating ? 'moving' : 'settled'
    };
    const targetBox = framedBox || cameraBox(bounds);
    if (animate) { camera(targetBox); window.demoState.animation_state = 'moving'; }
    else if (!animating) { view = targetBox; svg.setAttribute('viewBox', view.join(' ')); }
  }

  $('metrics').textContent = `${window.demoState.count} visible members · ${domains.length} constellations · ${next.metrics.nodes_visited} leaf visits · query ${lastQueryMs.toFixed(2)} ms · runtime LLM 0`;
}

function enterDomain(g, navId = null) {
  setMode('universe');
  overview = false;
  activeDomain = g;
  selected = [];
  zoom = 1;
  bounds = memberBounds(g.members);
  if (navId) setActiveButton(navId);
  render(true);
  setDetails();
}

function showOverview() {
  setMode('universe');
  overview = true;
  activeDomain = null;
  selected = [];
  zoom = 0.2;
  bounds = universe;
  setActiveButton('btnOverview');
  render(true);
  setDetails();
}

function zoomViewBox(factor) {
  if(activeMode==='wire'){if(factor<1)workspaceEditor?.zoomIn();else workspaceEditor?.zoomOut();return;}
  if (activeMode === 'lod100k') {
    if (factor < 1) ensureLod100k().zoomIn(); else ensureLod100k().zoomOut();
    return;
  }
  if (activeMode !== 'universe') return;
  if (overview && factor < 1 && modelDomain) { enterDomain(modelDomain, 'btnModels'); return; }
  const [vx, vy, vw, vh] = view;
  const nw = Math.max(180, Math.min((universe.maxX - universe.minX) * 1.1, vw * factor));
  const nh = Math.max(120, Math.min((universe.maxY - universe.minY) * 1.1, vh * factor));
  camera([vx + (vw - nw) / 2, vy + (vh - nh) / 2, nw, nh], 240);
}

// Initialize Phases 2-7 modules
const liveRunner = createLiveRunner({
  svgEl: $('wireSvg'),
  paletteEl: $('wirePalette'),
  toastEl: $('wireToast'),
  onReceipt: (run) => {
    setInspectorPayload(
      'Live Pipeline | '+run.status,
      lang==='kr'?`상태 ${run.status} · 실행 ${run.nodes_executed} · 재사용 ${run.nodes_reused??0} · 대기 ${run.nodes_dormant??0} · 런타임 LLM ${run.runtime_llm_calls??0}`:`Status ${run.status}; executed ${run.nodes_executed}, reused ${run.nodes_reused??0}, dormant ${run.nodes_dormant??0}; runtime LLM ${run.runtime_llm_calls??0}.`,
      'live_pipeline',
      run.result_sha256,
      run.elapsed_ms,
      run.nodes_executed,
      run
    );
  },
  onTraceFault: (fault, run) => {
    setInspectorPayload(
      `trace_localize · ${fault.fault_node_id}`,
      lang==='kr'?`${fault.fault_node_id}에서 ${fault.error_code} 확인. 영향 경로의 실행을 차단했습니다. 런타임 LLM 0.`:`Fault localized deterministically at ${fault.fault_node_id} (${fault.error_code}); affected descendants blocked; runtime LLM 0.`,
      'trace_localize',
      run.result_sha256,
      run.elapsed_ms,
      run.nodes_executed,
      fault
    );
  }
});

const compareSim = createCompareSimulator($('compareView'));
let lod100kInstance = null;
function ensureLod100k() {
  if (!lod100kInstance) {
    lod100kInstance = createLod100kViewer($('lodCanvas'), $('lodHud'), {domains,registryGraph});
  }
  return lod100kInstance;
}

const intro=createWorkspaceIntro({host:document.querySelector('#onboardingHost'),getLanguage:()=>lang,getState:()=>liveRunner.getState(),onRepair:()=>{if(activeMode==='wire'){workspaceEditor?.repair();return liveRunner.getState().lastRun;}},openWire:(kind)=>{
 setActiveButton('btnLiveWire');setMode('wire');
 if(kind==='broken'||kind==='broken-guided'){if(kind==='broken-guided')document.body.dataset.guidedRepair='true';else delete document.body.dataset.guidedRepair;liveRunner.resetPipeline();const run=liveRunner.injectBugNode();workspaceEditor?.fit();return run;}
 else {delete document.body.dataset.guidedRepair;workspaceEditor?.newWorkspace();workspaceEditor?.fit();}
}});
workspaceEditor=createWorkspaceEditor({runner:liveRunner,catalog:NODE_CATALOG,svg:$('wireSvg'),host:$('wireView'),language:()=>lang,active:()=>activeMode==='wire',openWire:()=>{setActiveButton('btnLiveWire');setMode('wire')},onInspect:(detail)=>setInspectorPayload(detail.node.defId,lang==='kr'?'로컬 노드 입출력·실행 증거':'Local node ports and execution evidence',detail.definition?.role||'node',detail.receipt?.output_sha256||'HOLD: no execution receipt',detail.receipt?.elapsed_ms??'–',detail.incoming.length+detail.outgoing.length,detail),onStatus:(detail)=>setInspectorPayload(lang==='kr'?'연결 변경':'Connection change',lang==='kr'?'선택 노드와 관련 연결만 제거':'Only selected nodes and incident connections detached','connection_diff','—','—',detail.removed_edges,detail)});
const paletteItems = registryGraph.nodes.map(n => ({
  kind: 'node',
  id: n.id,
  label: n.function_name || n.id,
  hint: n.group || metadata[n.id]?.kind || 'node'
}));

const cmdPalette = createCommandPalette({
  items: paletteItems,
  onSelect: (item) => {
    const targetDomain = domains.find(d => d.members.includes(item.id));
    if (targetDomain) {
      enterDomain(targetDomain);
      selected = [item.id];
      render(false);
      setDetails();
    }
  },
  onAction: (actionId) => {
    if (actionId === 'cmd:run') { setActiveButton('btnLiveWire'); setMode('wire'); liveRunner.runPipeline(); }
    else if (actionId === 'cmd:bug') { setActiveButton('btnLiveWire'); setMode('wire'); liveRunner.injectBugNode(); }
    else if (actionId === 'cmd:reset') { if (activeMode === 'lod100k') ensureLod100k().reset(); else if(activeMode==='wire')workspaceEditor?.fit(); else showOverview(); }
    else if (actionId === 'cmd:copy') { copyReceiptJson(); }
    else if (actionId === 'cmd:compare') { setActiveButton('btnCompare'); setMode('compare'); compareSim.play(); }
    else if (actionId === 'cmd:lod100k') { setActiveButton('btnLod100k'); setMode('lod100k'); }
    else if (actionId === 'cmd:lang') { toggleLang(); }
    else if (actionId === 'cmd:contrast') { toggleContrast(); }
  }
});

function copyReceiptJson() {
  const txt = JSON.stringify(lastInspectorJson, null, 2);
  navigator.clipboard?.writeText(txt).catch(() => {});
  $('btnCopyJson').textContent = lang === 'kr' ? '복사됨!' : 'Copied!';
  setTimeout(() => { $('btnCopyJson').textContent = lang === 'kr' ? 'JSON 복사' : 'Copy JSON'; }, 1200);
}

function toggleLang() {
  lang = lang === 'en' ? 'kr' : 'en';
  $('btnLang').textContent = lang.toUpperCase();
  applyI18n(lang); intro.update(); workspaceEditor?.updateLanguage(); if(activeMode==='wire') $('stageLegend').textContent=intro.dict().wire;
}

function toggleContrast() {
  highContrast = !highContrast;
  document.documentElement.dataset.contrast = highContrast ? 'high' : 'normal';
  $('btnContrast').classList.toggle('active', highContrast);
}

// Button bindings
$('btnOverview').onclick = showOverview;
$('btnModels').onclick = () => { if (modelDomain) enterDomain(modelDomain, 'btnModels'); };
$('btnPlugin').onclick = () => {
  setMode('universe'); overview = false; activeDomain = { group: 'plugin fixture' };
  selected = []; zoom = 1.8; bounds = pluginBounds; setActiveButton('btnPlugin'); render(true); setDetails();
};
$('btnAgent').onclick = () => { if (agentDomain) enterDomain(agentDomain, 'btnAgent'); };
$('btnResources').onclick = () => { if (resourceDomain) enterDomain(resourceDomain, 'btnResources'); };
$('btnLiveWire').onclick = () => { delete document.body.dataset.guidedRepair;setActiveButton('btnLiveWire'); setMode('wire');workspaceEditor?.fit(); liveRunner.runPipeline(); $('stage').scrollIntoView({block:'start',inline:'nearest'}); };
$('btnCompare').onclick = () => { setActiveButton('btnCompare'); setMode('compare'); compareSim.play(); $('stage').scrollIntoView({block:'start',inline:'nearest'}); };
$('btnLod100k').onclick = () => { setActiveButton('btnLod100k'); setMode('lod100k'); };
$('btnRunWire').onclick = () => liveRunner.runPipeline();
$('btnInjectBug').onclick = () => liveRunner.injectBugNode();
$('btnResetWire').onclick = () => { liveRunner.resetPipeline();workspaceEditor?.fit();liveRunner.runPipeline(); };
$('btnZoomIn').onclick = () => zoomViewBox(0.75);
$('btnZoomOut').onclick = () => zoomViewBox(1.33);
$('btnZoomReset').onclick = () => { if (activeMode === 'lod100k') ensureLod100k().reset(); else if(activeMode==='wire')workspaceEditor?.fit(); else showOverview(); };
$('btnCmdPalette').onclick = () => cmdPalette.open();
$('btnLang').onclick = toggleLang;
$('btnContrast').onclick = toggleContrast;
$('btnCopyJson').onclick = copyReceiptJson;

svg.addEventListener('wheel', e => { e.preventDefault(); zoomViewBox(e.deltaY > 0 ? 1.18 : 0.85); }, { passive: false });

render(false);
setDetails();

// Expose clean handles for automated Chromium verification
window.demoV3 = { liveRunner, workspaceEditor, intro, compareSim, get lod100k() { return ensureLod100k(); }, cmdPalette, setMode, toggleLang, toggleContrast };
window.demoV2Ready = true;

// Support deep-link from landing page examples (?mode=wire&preset=...)
const params = new URLSearchParams(location.search);
if (params.get('mode') === 'wire') {
  setActiveButton('btnLiveWire');
  setMode('wire');
  liveRunner.runPipeline();
} else if (params.get('mode') === 'compare') {
  setActiveButton('btnCompare');
  setMode('compare');
  compareSim.play();
} else if (params.get('mode') === 'lod100k') {
  setActiveButton('btnLod100k');
  setMode('lod100k');
}
