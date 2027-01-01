// src/ide/web/node_fabric.js
// Read-only inspector for the IDE session node fabric.
// Renders with textContent only. No timers, no polling, no execution, publish or replay.

const MAX_ITEMS = 512;
const MAX_TEXT = 120;
const MAX_ID = 256;
const SHORT_ID = 12;

// Only these declared effect values get a specific label. Anything else stays unclassified.
const EFFECTS = new Map([["workspace_read", "workspace read (declared)"], ["workspace_write", "workspace write (declared)"], ["lsp_state_read", "lsp state read (declared)"], ["lsp_state_write", "lsp state write (declared)"], ["lsp_process_access", "lsp process access (declared)"], ["terminal_state_read", "terminal state read (declared)"], ["environment_read", "environment read (declared)"], ["private_state_read", "private state read (declared)"], ["private_state_write", "private state write (declared)"], ["process_start", "process start (declared)"], ["process_cancel", "process cancel (declared)"], ["snapshot_read", "snapshot read (declared)"], ["snapshot_write", "snapshot write (declared)"], ["project_state_write", "project state write (declared)"], ["debugger_access", "debugger access (declared)"], ["debugger_state_write", "debugger state write (declared)"], ["debugger_control", "debugger control (declared)"], ["connection_write", "connection write (declared)"], ["connection_remove", "connection remove (declared)"], ["external_access", "external access (declared)"], ["external_execution", "external execution (declared)"], ["design_access", "design access (declared)"], ["model_invocation", "model invocation (declared)"], ["git_process_read", "git process read (declared)"], ["git_write", "git write (declared)"]]);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function str(value) {
  if (typeof value !== 'string') return '';
  const s = value.trim();
  return s.length > MAX_TEXT ? s.slice(0, MAX_TEXT) + '...' : s;
}

function idText(value) {
  return typeof value === 'string' ? value.trim().slice(0, MAX_ID) : '';
}

function count(value) {
  return Number.isSafeInteger(value) && value >= 0 ? value : null;
}

function effectLabel(value) {
  const key = typeof value === 'string' ? value.trim().toLowerCase() : '';
  return EFFECTS.get(key) || 'Effect not classified';
}

function httpLabel(value) {
  return Number.isInteger(value) && value >= 100 && value <= 599
    ? 'HTTP ' + value
    : 'HTTP not reported';
}

function names(value) {
  if (value && !Array.isArray(value) && typeof value==='object') value=Object.entries(value).map(([k,v])=>k+':'+v);
  if (!Array.isArray(value)) return 'not reported';
  const list = value.filter((v) => typeof v === 'string').slice(0, 20).map(str);
  if (!list.length) return value.length ? 'not reported' : 'none';
  return list.join(', ') + (value.length > list.length ? ', ...' : '');
}

// Short visible ID, full ID in title and in screen-reader text (title alone is not reliably accessible).
function shortId(label, value) {
  const full = idText(value);
  const wrap = el('span', 'nf-id');
  if (!full) {
    wrap.textContent = label + ' not reported';
    return wrap;
  }
  wrap.title = label + ' ' + full;
  const visible = el('code', 'nf-id__short', full.length > SHORT_ID ? full.slice(0, SHORT_ID) + '...' : full);
  visible.setAttribute('aria-hidden', 'true');
  const label1 = el('span', 'nf-id__label', label + ' ');
  label1.setAttribute('aria-hidden', 'true');
  wrap.append(label1, visible, el('span', 'nf-sr', label + ' ' + full));
  return wrap;
}

function fullId(label, value) {
  const full = idText(value);
  const row = el('div', 'nf-kv');
  row.append(el('span', 'nf-kv__k', label));
  row.append(full ? el('code', 'nf-id nf-id--full', full) : el('span', 'nf-kv__v', 'not reported'));
  return row;
}

function tag(text) {
  return el('span', 'nf-tag', text);
}

async function load(api) {
  const res = await api('/api/fabric');
  let http = null;
  let body = res;
  if (res && typeof res === 'object' && typeof res.json === 'function' && 'status' in res) {
    http = Number.isInteger(res.status) ? res.status : null;
    if (!res.ok) return { ok: false, http };
    body = await res.json();
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return { ok: false, http };
  return { ok: true, http, body };
}

function orderEdges(raw) {
  return raw
    .map((edge, index) => ({ edge, index }))
    .filter((x) => x.edge && typeof x.edge === 'object')
    .sort((a, b) => {
      const sa = count(a.edge.sequence);
      const sb = count(b.edge.sequence);
      const ka = sa === null ? Number.MAX_SAFE_INTEGER : sa;
      const kb = sb === null ? Number.MAX_SAFE_INTEGER : sb;
      return ka - kb || a.index - b.index;
    })
    .map((x) => x.edge);
}

export async function mountNodeFabric(container, api) {
  if (!container || typeof container.appendChild !== 'function') {
    throw new TypeError('mountNodeFabric: container element required');
  }
  if (typeof api !== 'function') {
    throw new TypeError('mountNodeFabric: api function required');
  }
  const prior = container.querySelector('#node-fabric-panel');
  if (prior) prior.remove();

  const section = el('section', 'nf-panel');
  section.id = 'node-fabric-panel';
  section.setAttribute('aria-labelledby', 'node-fabric-title');

  const head = el('div', 'nf-head');
  const title = el('h2', 'nf-title', 'Node fabric');
  title.id = 'node-fabric-title';
  const button = el('button', 'nf-btn', 'Refresh');
  button.type = 'button';
  button.id = 'node-fabric-refresh';
  button.setAttribute('aria-describedby', 'node-fabric-status');
  head.append(title, button);

  const status = el('p', 'nf-status', 'Not loaded.');
  status.id = 'node-fabric-status';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');

  const counts = el('dl', 'nf-counts');
  const countCells = {};
  for (const [key, label] of [['registered', 'Registered'], ['invoked', 'Invoked'], ['edges', 'Edges']]) {
    const group = el('div', 'nf-count');
    const dd = el('dd', 'nf-count__v', 'not reported');
    group.append(el('dt', 'nf-count__k', label), dd);
    counts.append(group);
    countCells[key] = dd;
  }

  const connectionsTitle=el('h3','nf-subtitle','Verified port connections');
  const connections=el('ul','nf-list');connections.id='node-fabric-connections';
  const edgesTitle = el('h3', 'nf-subtitle', 'Invocations (session -> node), in sequence order');
  edgesTitle.id = 'node-fabric-edges-title';
  const edgesList = el('ol', 'nf-list');
  edgesList.id = 'node-fabric-edges';
  edgesList.setAttribute('role', 'list');
  edgesList.setAttribute('aria-labelledby', 'node-fabric-edges-title');
  const edgesEmpty = el('p', 'nf-empty', 'No invocations reported.');
  edgesEmpty.hidden = true;

  const details = el('details', 'nf-registry');
  const summary = el('summary', 'nf-summary', 'Registry');
  const registryList = el('ul', 'nf-list');
  registryList.id = 'node-fabric-registry';
  registryList.setAttribute('role', 'list');
  registryList.setAttribute('aria-label', 'Registered nodes');
  const registryEmpty = el('p', 'nf-empty', 'No registered nodes reported.');
  registryEmpty.hidden = true;
  details.append(summary, registryList, registryEmpty);

  section.append(head, status, counts, edgesTitle, edgesList, edgesEmpty, details);
  section.append(connectionsTitle,connections);
  container.appendChild(section);

  function clear() {
    edgesList.replaceChildren();
    registryList.replaceChildren();
    edgesEmpty.hidden = true;
    registryEmpty.hidden = true;
    summary.textContent = 'Registry';
    for (const key of Object.keys(countCells)) countCells[key].textContent = 'not reported';
  }

  function hold(http) {
    clear();
    status.dataset.state = 'hold';
    status.textContent = 'HOLD: fabric data unavailable' + (http ? ' (HTTP ' + http + ')' : '') + '. Nothing is shown.';
  }

  function render(body, http) {
    const reported = body.counts && typeof body.counts === 'object' ? body.counts : {};
    const rCount = { registered: count(reported.registered), invoked: count(reported.invoked), edges: count(reported.edges) };
    for (const key of Object.keys(countCells)) {
      countCells[key].textContent = rCount[key] === null ? 'not reported' : String(rCount[key]);
    }

    connections.replaceChildren(...(Array.isArray(body.connections)?body.connections:[]).slice(-512).map(c=>el('li','nf-edge',`${str(c.type)}: #${c.from_sequence} -> #${c.to_sequence} (${str(c.status)})`)));
    const rawEdges = Array.isArray(body.edges) ? body.edges : null;
    const rawNodes = Array.isArray(body.nodes) ? body.nodes : null;
    const edges = rawEdges ? orderEdges(rawEdges) : [];
    const shownEdges = edges.slice(0, MAX_ITEMS);
    const edgesTruncated = edges.length > shownEdges.length;

    const invokedIds = new Set();
    for (const edge of edges) {
      const id = idText(edge.node_id);
      if (id) invokedIds.add(id);
    }

    const edgeItems = shownEdges.map((edge) => {
      const li = el('li', 'nf-edge');
      const seq = count(edge.sequence);
      const row = el('div', 'nf-row');
      const rel = el('span', 'nf-rel');
      rel.append(el('span', 'nf-rel__src', 'This session ->'), shortId('Node', edge.node_id));
      row.append(el('span', 'nf-seq', seq === null ? '#?' : '#' + seq), rel);
      const meta = el('div', 'nf-meta');
      const st = str(edge.status);
      meta.append(
        tag(effectLabel(edge.effect)),
        tag(httpLabel(edge.http_status)),
        tag(st ? 'Status: ' + st : 'Status not reported'),
        shortId('Address', edge.address),
      );
      li.append(row, meta);
      return li;
    });
    edgesList.replaceChildren(...edgeItems);
    edgesList.hidden = edgeItems.length === 0;
    edgesEmpty.hidden = edgeItems.length !== 0;
    edgesEmpty.textContent = rawEdges ? 'No invocations reported.' : 'Invocation list not reported.';

    const nodes = rawNodes ? rawNodes.filter((n) => n && typeof n === 'object') : [];
    const shownNodes = nodes.slice(0, MAX_ITEMS);
    const nodeItems = shownNodes.map((node) => {
      const li = el('li', 'nf-node');
      const id = idText(node.node_id);
      let state;
      const times=count(reported.by_node_address?.[node.address]);
      if (times===null) state = 'Invocation not determined';
      else state = times>0 ? `Invoked in this session (${times})` : 'Registered, not invoked';
      const tags = el('div', 'nf-meta');
      const stateTag = tag(state);
      stateTag.classList.add(times>0 ? 'nf-tag--invoked' : 'nf-tag--registered');
      tags.append(stateTag, tag(effectLabel(node.effect)));
      li.append(
        fullId('Node ID', node.node_id),
        fullId('Address', node.address),
        tags,
        el('div', 'nf-io', 'Inputs: ' + names(node.inputs)),
        el('div', 'nf-io', 'Outputs: ' + names(node.outputs)),
      );
      return li;
    });
    registryList.replaceChildren(...nodeItems);
    registryList.hidden = nodeItems.length === 0;
    registryEmpty.hidden = nodeItems.length !== 0;
    registryEmpty.textContent = rawNodes ? 'No registered nodes reported.' : 'Registry not reported.';
    summary.textContent = 'Registry (' + (rCount.registered === null ? 'count not reported' : rCount.registered + ' registered') + ')';

    const parts = [];
    parts.push('Loaded' + (http ? ', HTTP ' + http : '') + '.');
    parts.push(edges.length + ' edge' + (edges.length === 1 ? '' : 's') + ' listed.');
    if (edgesTruncated) parts.push('Showing first ' + shownEdges.length + '.');
    if (nodes.length > shownNodes.length) parts.push('Registry shows first ' + shownNodes.length + '.');
    let held = false;
    if (!rawEdges || !rawNodes) {
      held = true;
      parts.unshift('HOLD: response incomplete.');
    }
    if (rCount.edges !== null && rawEdges && rCount.edges !== edges.length) {
      held = true;
      parts.unshift('HOLD: reported edge count ' + rCount.edges + ' differs from ' + edges.length + ' listed.');
    }
    status.dataset.state = held ? 'hold' : 'loaded';
    status.textContent = parts.join(' ');
  }

  let generation = 0;
  let busy = false;

  async function refresh() {
    const mine = ++generation;
    busy = true;
    section.setAttribute('aria-busy', 'true');
    button.setAttribute('aria-disabled', 'true');
    status.dataset.state = 'loading';
    status.textContent = 'Loading fabric...';
    let result;
    try {
      result = await load(api);
    } catch {
      result = { ok: false, http: null };
    }
    if (mine !== generation) return;
    try {
      if (result.ok) render(result.body, result.http);
      else hold(result.http);
    } catch {
      hold(null);
    } finally {
      busy = false;
      section.removeAttribute('aria-busy');
      button.removeAttribute('aria-disabled');
    }
  }

  // aria-disabled instead of disabled keeps keyboard focus on the button while loading.
  button.addEventListener('click', () => {
    if (!busy) refresh();
  });

  await refresh();
  return { element: section, refresh };
}
