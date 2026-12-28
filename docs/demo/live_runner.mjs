import { sha256Hex } from './vendor/sha256_preview.mjs';

const NS = 'http://www.w3.org/2000/svg';
const el = (name, attrs = {}, text = null) => {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== null) e.textContent = text;
  return e;
};

export const NODE_CATALOG = [
  {
    id: 'ingest.ci_log.v1',
    label: 'ingest.ci_log.v1',
    short: 'Ingest CI Log',
    role: 'source',
    inType: 'none',
    outType: 'json',
    exec: () => ({ jobs: 201, failed: 3, cache_hits: 198, ts: '2026-12-28T00:00:00Z' })
  },
  {
    id: 'json.normalize.v1',
    label: 'json.normalize.v1',
    short: 'Normalize JSON',
    role: 'transform',
    inType: 'json',
    outType: 'canonical_json',
    exec: (input) => {
      if (!input || typeof input !== 'object') throw { code: 'CONTRACT_TYPE_MISMATCH', expected: 'object(json)', observed: typeof input };
      const sorted = {};
      for (const k of Object.keys(input).sort()) sorted[k] = input[k];
      return { canonical: JSON.stringify(sorted), keys: Object.keys(sorted).length, raw: sorted };
    }
  },
  {
    id: 'filter.anomaly.v1',
    label: 'filter.anomaly.v1',
    short: 'Filter Anomalies',
    role: 'transform',
    inType: 'canonical_json',
    outType: 'summary',
    exec: (input) => {
      if (!input || typeof input.canonical !== 'string') throw { code: 'MISSING_CANONICAL_FIELD', expected: 'canonical_json', observed: input };
      const r = input.raw || {};
      return { total_jobs: r.jobs ?? 0, anomalies: r.failed ?? 0, pass_rate: r.jobs ? +(((r.jobs - (r.failed || 0)) / r.jobs) * 100).toFixed(2) : 100, canonical: input.canonical };
    }
  },
  {
    id: 'hash.sha256.v1',
    label: 'hash.sha256.v1',
    short: 'Seal SHA-256',
    role: 'crypto',
    inType: 'any',
    outType: 'digest',
    exec: (input) => {
      const payload = typeof input === 'string' ? input : JSON.stringify(input ?? {});
      return { digest: sha256Hex(payload), bytes: payload.length, runtime_llm_calls: 0 };
    }
  },
  {
    id: 'report.receipt.v1',
    label: 'report.receipt.v1',
    short: 'Emit Receipt',
    role: 'sink',
    inType: 'digest',
    outType: 'receipt',
    exec: (input) => {
      if (!input || !/^[a-f0-9]{64}$/.test(input.digest || '')) throw { code: 'INVALID_SHA256_INPUT', expected: '64-char hex digest', observed: input };
      return { status: 'VERIFIED', sealed_sha256: input.digest, bytes: input.bytes, runtime_llm_calls: 0 };
    }
  },
  {
    id: 'bug.corrupt_schema.v1',
    label: 'bug.corrupt_schema.v1',
    short: 'Buggy Node (Inject)',
    role: 'bug',
    inType: 'any',
    outType: 'corrupt',
    exec: () => {
      throw {
        code: 'SCHEMA_VIOLATION',
        expected_contract: 'canonical_json{jobs:int, failed:int}',
        observed_value: { jobs: 'NaN_CORRUPTED', payload: null },
        hint: 'Deterministic contract mismatch localized at bug.corrupt_schema.v1'
      };
    }
  }
];

export function createLiveRunner({ svgEl, paletteEl, toastEl, onReceipt, onTraceFault }) {
  const catalogMap = new Map(NODE_CATALOG.map(n => [n.id, n]));
  let nodes = [
    { uid: 'n1', defId: 'ingest.ci_log.v1', x: 130, y: 210 },
    { uid: 'n2', defId: 'json.normalize.v1', x: 390, y: 210 },
    { uid: 'n3', defId: 'hash.sha256.v1', x: 650, y: 210 },
    { uid: 'n4', defId: 'report.receipt.v1', x: 910, y: 210 }
  ];
  let edges = [
    { id: 'e1', from: 'n1', to: 'n2' },
    { id: 'e2', from: 'n2', to: 'n3' },
    { id: 'e3', from: 'n3', to: 'n4' }
  ];
  let pendingFrom = null;
  let dragging = null;
  let lastRun = null;
  let uidSeq = 10;

  const edgeLayer = el('g', { id: 'wireEdges' });
  const tempLayer = el('g', { id: 'wireTemp' });
  const nodeLayer = el('g', { id: 'wireNodes' });
  svgEl.replaceChildren(edgeLayer, tempLayer, nodeLayer);

  function showToast(msg, kind = 'info') {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.dataset.kind = kind;
    toastEl.hidden = false;
  }

  function addNode(defId) {
    if (nodes.length >= 6) {
      showToast('Max 6 nodes on canvas — detach or remove one first', 'warn');
      return null;
    }
    const existing = nodes.find(n => n.defId === defId);
    if (existing && defId === 'bug.corrupt_schema.v1') {
      showToast('Bug node already injected on canvas', 'warn');
      return existing;
    }
    const uid = 'n' + (++uidSeq);
    const col = nodes.length % 3;
    const row = Math.floor(nodes.length / 3);
    const node = { uid, defId, x: 180 + col * 290, y: 150 + row * 190 };
    nodes.push(node);
    showToast(`Added ${defId} — connect ports to install`, 'install');
    draw();
    return node;
  }

  function removeNode(uid) {
    nodes = nodes.filter(n => n.uid !== uid);
    edges = edges.filter(e => e.from !== uid && e.to !== uid);
    if (pendingFrom === uid) pendingFrom = null;
    showToast(`Removed node ${uid} (detached all edges)`, 'detach');
    draw();
  }

  function connect(fromUid, toUid) {
    if (fromUid === toUid) return false;
    if (edges.some(e => e.from === fromUid && e.to === toUid)) return false;
    // Prevent simple cycle
    const reach = new Set([toUid]);
    let changed = true;
    while (changed) {
      changed = false;
      for (const e of edges) {
        if (reach.has(e.from) && !reach.has(e.to)) { reach.add(e.to); changed = true; }
      }
    }
    if (reach.has(fromUid)) {
      showToast('Cycle rejected — DAG required', 'warn');
      return false;
    }
    edges.push({ id: `e_${fromUid}_${toUid}`, from: fromUid, to: toUid });
    const a = nodes.find(n => n.uid === fromUid)?.defId || fromUid;
    const b = nodes.find(n => n.uid === toUid)?.defId || toUid;
    showToast(`Installed (Wired): ${a} → ${b}`, 'install');
    draw();
    return true;
  }

  function detach(edgeId) {
    const e = edges.find(x => x.id === edgeId);
    if (!e) return;
    edges = edges.filter(x => x.id !== edgeId);
    const a = nodes.find(n => n.uid === e.from)?.defId || e.from;
    const b = nodes.find(n => n.uid === e.to)?.defId || e.to;
    showToast(`Detached (Uninstalled): ${a} ✕ ${b}`, 'detach');
    draw();
  }

  function injectBugNode() {
    // Remove old bug node if any, inject between n2 and n3 (or first active edge)
    const oldBug = nodes.find(n => n.defId === 'bug.corrupt_schema.v1');
    if (oldBug) removeNode(oldBug.uid);
    const targetEdge = edges[1] || edges[0];
    const bugUid = 'n' + (++uidSeq);
    if (targetEdge) {
      const a = nodes.find(n => n.uid === targetEdge.from);
      const b = nodes.find(n => n.uid === targetEdge.to);
      const bx = a && b ? Math.round((a.x + b.x) / 2) : 520;
      const by = a && b ? Math.round((a.y + b.y) / 2) + 125 : 340;
      nodes.push({ uid: bugUid, defId: 'bug.corrupt_schema.v1', x: bx, y: by });
      edges = edges.filter(e => e.id !== targetEdge.id);
      edges.push({ id: `e_${targetEdge.from}_${bugUid}`, from: targetEdge.from, to: bugUid });
      edges.push({ id: `e_${bugUid}_${targetEdge.to}`, from: bugUid, to: targetEdge.to });
    } else {
      nodes.push({ uid: bugUid, defId: 'bug.corrupt_schema.v1', x: 520, y: 340 });
    }
    showToast('Injected bug.corrupt_schema.v1 — click RUN to trace_localize', 'warn');
    draw();
    return runPipeline();
  }

  function resetPipeline() {
    nodes = [
      { uid: 'n1', defId: 'ingest.ci_log.v1', x: 130, y: 210 },
      { uid: 'n2', defId: 'json.normalize.v1', x: 390, y: 210 },
      { uid: 'n3', defId: 'hash.sha256.v1', x: 650, y: 210 },
      { uid: 'n4', defId: 'report.receipt.v1', x: 910, y: 210 }
    ];
    edges = [
      { id: 'e1', from: 'n1', to: 'n2' },
      { id: 'e2', from: 'n2', to: 'n3' },
      { id: 'e3', from: 'n3', to: 'n4' }
    ];
    pendingFrom = null;
    lastRun = null;
    showToast('Pipeline reset to 4-node verified chain', 'info');
    draw();
  }

  function loadPreset(preset) {
    nodes = preset.nodes.map(n => ({ ...n }));
    edges = preset.edges.map(e => ({ ...e }));
    pendingFrom = null;
    lastRun = null;
    showToast(`Loaded preset: ${preset.title}`, 'install');
    draw();
    return runPipeline();
  }

  function topoOrder() {
    const inDeg = new Map(nodes.map(n => [n.uid, 0]));
    for (const e of edges) inDeg.set(e.to, (inDeg.get(e.to) || 0) + 1);
    const q = nodes.filter(n => inDeg.get(n.uid) === 0).map(n => n.uid);
    const order = [];
    while (q.length) {
      const u = q.shift();
      order.push(u);
      for (const e of edges.filter(x => x.from === u)) {
        inDeg.set(e.to, inDeg.get(e.to) - 1);
        if (inDeg.get(e.to) === 0) q.push(e.to);
      }
    }
    return order;
  }

  function runPipeline() {
    const tStart = performance.now();
    const order = topoOrder();
    const outputs = new Map();
    const trace = [];
    const nodeStatus = new Map();
    const edgeStatus = new Map();
    let fault = null;

    for (const uid of order) {
      const node = nodes.find(n => n.uid === uid);
      const def = catalogMap.get(node.defId);
      const incoming = edges.filter(e => e.to === uid);
      const outgoing = edges.filter(e => e.from === uid);
      if (def.role !== 'source' && incoming.length === 0 && outgoing.length === 0) continue;
      if (fault) {
        nodeStatus.set(uid, 'skipped');
        for (const e of incoming) edgeStatus.set(e.id, 'skipped');
        continue;
      }
      const upstreamVal = incoming.length ? outputs.get(incoming[incoming.length - 1].from) : undefined;
      const nt0 = performance.now();
      try {
        const out = def.exec(upstreamVal);
        const dt = performance.now() - nt0;
        const outSha = sha256Hex(JSON.stringify(out));
        outputs.set(uid, out);
        nodeStatus.set(uid, 'ok');
        for (const e of incoming) edgeStatus.set(e.id, 'active');
        trace.push({ uid, node_id: def.id, status: 'OK', elapsed_ms: +dt.toFixed(3), output_sha256: outSha });
      } catch (err) {
        const dt = performance.now() - nt0;
        nodeStatus.set(uid, 'fault');
        for (const e of incoming) edgeStatus.set(e.id, 'fault');
        const prevStep = trace[trace.length - 1] || null;
        fault = {
          tool: 'trace_localize',
          status: 'FAULT_LOCALIZED',
          fault_node_uid: uid,
          fault_node_id: def.id,
          error_code: err?.code || 'RUNTIME_FAULT',
          expected_contract: err?.expected_contract || err?.expected || def.inType,
          observed_value: err?.observed_value ?? err?.observed ?? String(err),
          upstream_node_id: prevStep?.node_id || null,
          upstream_sha256: prevStep?.output_sha256 || null,
          elapsed_ms: +dt.toFixed(3),
          runtime_llm_calls: 0
        };
        trace.push({ uid, node_id: def.id, status: 'FAULT', elapsed_ms: +dt.toFixed(3), error: fault.error_code });
      }
    }

    const totalMs = performance.now() - tStart;
    const finalSha = sha256Hex(JSON.stringify({ order, trace, fault }));
    lastRun = {
      status: fault ? 'FAULT_LOCALIZED' : 'PASS',
      nodes_executed: trace.length,
      edges_active: edges.length,
      elapsed_ms: +totalMs.toFixed(3),
      result_sha256: finalSha,
      runtime_llm_calls: 0,
      trace,
      fault
    };
    draw();
    if (fault) {
      showToast(`trace_localize: FAULT at ${fault.fault_node_id}`, 'fault');
      onTraceFault?.(fault, lastRun);
    } else {
      showToast(`RUN PASS · ${totalMs.toFixed(2)} ms · SHA ${finalSha.slice(0, 12)}…`, 'ok');
      onReceipt?.(lastRun);
    }
    return lastRun;
  }

  function svgPoint(evt) {
    const pt = svgEl.createSVGPoint();
    pt.x = evt.clientX;
    pt.y = evt.clientY;
    return pt.matrixTransform(svgEl.getScreenCTM().inverse());
  }

  function draw() {
    edgeLayer.replaceChildren();
    nodeLayer.replaceChildren();
    tempLayer.replaceChildren();

    const statusByNode = new Map();
    if (lastRun) {
      for (const s of lastRun.trace) statusByNode.set(s.uid, s.status === 'OK' ? 'ok' : 'fault');
      for (const n of nodes) if (!statusByNode.has(n.uid) && lastRun.fault) statusByNode.set(n.uid, 'skipped');
    }

    for (const e of edges) {
      const a = nodes.find(n => n.uid === e.from);
      const b = nodes.find(n => n.uid === e.to);
      if (!a || !b) continue;
      const x1 = a.x + 92, y1 = a.y;
      const x2 = b.x - 92, y2 = b.y;
      const mx = (x1 + x2) / 2;
      const d = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
      const st = statusByNode.get(b.uid) || 'idle';
      const path = el('path', {
        d,
        class: `wire-edge wire-${st}`,
        'data-edge-id': e.id,
        role: 'button',
        tabindex: 0,
        'aria-label': `Detach wire ${a.defId} to ${b.defId}`
      });
      path.append(el('title', {}, `Click wire to detach (${a.defId} → ${b.defId})`));
      path.addEventListener('click', () => detach(e.id));
      edgeLayer.append(path);
    }

    for (const n of nodes) {
      const def = catalogMap.get(n.defId) || { label: n.defId, short: n.defId, role: 'transform' };
      const st = statusByNode.get(n.uid) || 'idle';
      const g = el('g', {
        class: `wire-node wire-role-${def.role} wire-state-${st}`,
        'data-uid': n.uid,
        'data-def-id': n.defId,
        transform: `translate(${n.x} ${n.y})`
      });

      const rect = el('rect', { x: -92, y: -34, width: 184, height: 68, rx: 12 });
      const title = el('text', { class: 'wn-title', x: 0, y: -7 }, def.short);
      const sub = el('text', { class: 'wn-sub', x: 0, y: 12 }, def.id);
      const badgeText = st === 'fault' ? 'FAULT · TRACE' : st === 'ok' ? 'VERIFIED · 0 LLM' : def.role.toUpperCase();
      const badge = el('text', { class: 'wn-badge', x: 0, y: 27 }, badgeText);

      // Input port (left) & Output port (right)
      const inPort = el('circle', {
        class: 'wire-port port-in',
        cx: -92, cy: 0, r: 8,
        'data-port': 'in', 'data-uid': n.uid,
        role: 'button', tabindex: 0, 'aria-label': `Input port of ${def.id}`
      });
      const outPort = el('circle', {
        class: `wire-port port-out${pendingFrom === n.uid ? ' port-armed' : ''}`,
        cx: 92, cy: 0, r: 8,
        'data-port': 'out', 'data-uid': n.uid,
        role: 'button', tabindex: 0, 'aria-label': `Output port of ${def.id}`
      });

      // Detach/remove mini button
      const delBtn = el('g', { class: 'wn-del', transform: 'translate(78 -24)', role: 'button', tabindex: 0, 'aria-label': `Remove ${def.id}` });
      delBtn.append(el('circle', { r: 9 }), el('text', { x: 0, y: 3.5 }, '×'));
      delBtn.addEventListener('click', ev => { ev.stopPropagation(); removeNode(n.uid); });

      outPort.addEventListener('click', ev => {
        ev.stopPropagation();
        pendingFrom = pendingFrom === n.uid ? null : n.uid;
        showToast(pendingFrom ? `Wiring from ${def.id} — click target left port` : 'Wiring cancelled', 'info');
        draw();
      });

      inPort.addEventListener('click', ev => {
        ev.stopPropagation();
        if (pendingFrom && pendingFrom !== n.uid) {
          connect(pendingFrom, n.uid);
          pendingFrom = null;
          draw();
        }
      });

      // Drag to move node
      rect.addEventListener('pointerdown', ev => {
        const pt = svgPoint(ev);
        dragging = { uid: n.uid, ox: pt.x - n.x, oy: pt.y - n.y };
        svgEl.setPointerCapture?.(ev.pointerId);
      });

      g.append(rect, title, sub, badge, inPort, outPort, delBtn);
      nodeLayer.append(g);
    }

    // Auto-frame viewBox with generous padding so 0 clipped on desktop & mobile
    if (nodes.length) {
      const minX = Math.min(...nodes.map(n => n.x)) - 135;
      const maxX = Math.max(...nodes.map(n => n.x)) + 135;
      const minY = Math.min(...nodes.map(n => n.y)) - 85;
      const maxY = Math.max(...nodes.map(n => n.y)) + 85;
      svgEl.setAttribute('viewBox', `${minX} ${minY} ${Math.max(520, maxX - minX)} ${Math.max(320, maxY - minY)}`);
    }
  }

  svgEl.addEventListener('pointermove', ev => {
    if (!dragging) return;
    const pt = svgPoint(ev);
    const n = nodes.find(x => x.uid === dragging.uid);
    if (!n) return;
    n.x = Math.round(pt.x - dragging.ox);
    n.y = Math.round(pt.y - dragging.oy);
    draw();
  });
  svgEl.addEventListener('pointerup', () => { dragging = null; });

  // Render palette buttons
  if (paletteEl) {
    paletteEl.replaceChildren();
    for (const def of NODE_CATALOG.filter(n => n.role !== 'bug')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'palette-chip';
      btn.textContent = `+ ${def.short}`;
      btn.title = `Add ${def.id} to workbench`;
      btn.addEventListener('click', () => addNode(def.id));
      paletteEl.append(btn);
    }
  }

  draw();

  return {
    addNode,
    connect,
    detach,
    injectBugNode,
    resetPipeline,
    loadPreset,
    runPipeline,
    getState: () => ({ nodeCount: nodes.length, edgeCount: edges.length, lastRun })
  };
}
