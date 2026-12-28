import { sha } from './registry_lod_sync.mjs';

const LIMIT = 1e7;
const SECTORS = Array.from({length:36},(_,i)=>[600+(i%6)*2200,2600+Math.floor(i/6)*2200,0]);

const clamp = (v) => Math.max(-LIMIT, Math.min(LIMIT, Math.round(v)));
const unit = (hex, off) => (parseInt(hex.slice(off, off + 8), 16) / 0xffffffff) * 2 - 1;

function makeNode(id, x, y, z, source_sha256, pin_scope, group, function_name, ports, code_sha256, result_sha256) {
  return { id, x, y, z, source_sha256, pin_scope, group, function_name, ports, code_sha256, result_sha256 };
}

function makeEdge(id, from, to, kind, source_sha256) {
  return { id, from, to, kind, source_sha256 };
}

function place(x, y, z, occupied) {
  let cx = clamp(x), cy = clamp(y), cz = clamp(z);
  for (let i = 0; i < 4096; i++) {
    const k = `${cx},${cy},${cz}`;
    if (!occupied.has(k)) {
      occupied.add(k);
      return [cx, cy, cz];
    }
    cx = clamp(cx + 37);
    cy = clamp(cy + 29);
    cz = clamp(cz + 19);
  }
  throw new Error('Coordinate collision resolution exhausted');
}

function copyNode(n, occupied) {
  const [x, y, z] = place(Number(n.x) || 0, Number(n.y) || 0, Number(n.z) || 0, occupied);
  return makeNode(
    String(n.id), x, y, z, String(n.source_sha256 || ''), String(n.pin_scope || ''),
    String(n.group || ''), String(n.function_name || ''), {...n.ports}, n.code_sha256, n.result_sha256
  );
}

export function mergeModelStars(registry, manifest, plugin = null) {
  const nodes = [], edges = [], providerIds = [], modelIds = [];
  const metadata = {}, nodeIds = new Set(), edgeIds = new Set(), occupied = new Set();
  const modelKeyToId = new Map(), modelCoords = new Map();

  for (const src of [registry, plugin]) {
    if (!src) continue;
    for (const n of src.nodes || []) {
      if (!n || !n.id || nodeIds.has(n.id)) throw Error('Duplicate graph node');
      nodeIds.add(n.id);
      nodes.push(copyNode(src===plugin?{...n,y:n.y+900}:n, occupied));
    }
    for (const e of src.edges || []) {
      if (!e || !e.id || edgeIds.has(e.id)) throw Error('Duplicate graph edge');
      edgeIds.add(e.id);
      edges.push(makeEdge(String(e.id), String(e.from), String(e.to), String(e.kind), String(e.source_sha256 || '')));
    }
  }

  const mResult = String(manifest?.result_sha256 || '');
  if(!Array.isArray(manifest?.providers)||manifest.providers.length>36)throw Error('Provider catalog bound');
  const providers = [...manifest.providers].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0); const providerSlots=new Set();

  for (let i = 0; i < providers.length; i++) {
    const p = providers[i];
    if (!p || !p.id) continue;
    const pHash = sha(`provider:${p.id}`);
    const pid = `provider_${pHash.slice(0, 16)}`;
    if (nodeIds.has(pid)) throw new Error(`Provider ID collision: ${pid}`);
    let slot=parseInt(pHash.slice(0,8),16)%SECTORS.length;while(providerSlots.has(slot))slot=(slot+1)%SECTORS.length;providerSlots.add(slot);const sec=SECTORS[slot];
    const [px,py,pz]=place(...sec,occupied);
    nodeIds.add(pid);
    providerIds.push(pid);
    nodes.push(makeNode(pid, px, py, pz, mResult, 'catalog', 'model_provider', p.id, {}, null, null));
    metadata[pid] = { kind: 'provider', id: String(p.id), evidence_status: p.evidence_status || null, model_count: Number(p.model_count) || 0 };

    if(!Array.isArray(p.models)||p.models.length>256)throw Error('Model catalog bound');
    const models = [...p.models].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);const modelSlots=new Set([170]);
    for (const m of models) {
      if (!m || !m.id) continue;
      const mHash = sha(`model:${p.id}:${m.id}`);
      const mid = `model_${mHash.slice(0, 16)}`;
      if (nodeIds.has(mid)) throw new Error(`Model ID collision: ${mid}`);
      let s=parseInt(mHash.slice(0,8),16)%320;while(modelSlots.has(s))s=(s+1)%320;modelSlots.add(s);const [mx,my,mz]=place(px+(s%20-10)*75,py+(Math.floor(s/20)-8)*75,0,occupied);
      nodeIds.add(mid);
      modelIds.push(mid);
      modelKeyToId.set(`${p.id}::${m.id}`, mid);
      modelCoords.set(mid, [mx, my, mz]);
      nodes.push(makeNode(mid, mx, my, mz, mResult, 'catalog', 'model_catalog', m.id, {}, null, null));
      metadata[mid] = {
        kind: 'model', id: String(m.id), name: String(m.name || m.id), provider: String(m.provider || p.id),
        status: m.status || null, listed: Boolean(m.listed), capabilities: Array.isArray(m.capabilities) ? [...m.capabilities] : [],
        quota_group_ids: Array.isArray(m.quota_group_ids) ? [...m.quota_group_ids] : [], reasons: Array.isArray(m.reasons) ? [...m.reasons] : []
      };
      const eid = `edge_${sha(`catalog_contains:${pid}:${mid}`).slice(0, 16)}`;
      if (!edgeIds.has(eid)) {
        edgeIds.add(eid);
        edges.push(makeEdge(eid, pid, mid, 'catalog_contains', mResult));
      }
    }
  }

  for (const a of manifest?.assignments || []) {
    if (!a || !a.job_id || !a.provider || !a.model_id || !(/^[a-f0-9]{64}$/.test(a.evidence_sha256||'')) || !['assigned','preflight','running','completed','failed','HOLD'].includes(a.state)) continue;
    const mid = modelKeyToId.get(`${a.provider}::${a.model_id}`);
    if (!mid) continue;
    const tHash = sha(`task:${a.job_id}:${a.evidence_sha256}`);
    const tid = `task_${tHash.slice(0, 16)}`;
    if (!nodeIds.has(tid)) {
      const [mx, my, mz] = modelCoords.get(mid);
      const [tx, ty, tz] = place(mx + unit(tHash, 0) * 140, my + unit(tHash, 8) * 140, 0, occupied);
      nodeIds.add(tid);
      nodes.push(makeNode(tid, tx, ty, tz, a.evidence_sha256, 'assignment', 'verified_task', 'Receipt '+a.job_id, {}, null, null));
      metadata[tid] = { kind: 'assignment', job_id: String(a.job_id), provider: String(a.provider), model_id: String(a.model_id), state: String(a.state || 'verified'), evidence_sha256: a.evidence_sha256 };
    }
    const eid = `edge_${sha(`verified_assignment:${mid}:${tid}`).slice(0, 16)}`;
    if (!edgeIds.has(eid)) {
      edgeIds.add(eid);
      edges.push(makeEdge(eid, mid, tid, 'verified_assignment', a.evidence_sha256));
    }
  }

  const revision=1;
  return { snapshot: { revision, nodes, edges }, metadata, providerIds, modelIds };
}
