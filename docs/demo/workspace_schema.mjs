const SCHEMA_VERSION = "nol.demo.workspace.v1";
const SHARE_PREFIX = "nol1.";
const MAX_JSON_BYTES = 2 * 1024 * 1024;
const MAX_SHARE_CHARS = 20 * 1024;
const MAX_NODES = 3000;
const MAX_EDGES = 12000;
const MAX_GROUPS = 200;
const MAX_COORD = 1e7;

const ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const PORT_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;
const B64URL_RE = /^[A-Za-z0-9_-]+$/;
const FORBIDDEN_KEYS = new Set(["__proto__", "constructor", "prototype"]);

const textEncoder = new TextEncoder();
const textDecoder = new TextDecoder("utf-8", { fatal: true });

class WorkspaceError extends Error {
  constructor(code) {
    super(code);
    this.name = "WorkspaceError";
    this.code = code;
  }
}

function fail(code) {
  throw new WorkspaceError(code);
}

function isPlainObject(val) {
  if (typeof val !== "object" || val === null || Array.isArray(val)) {
    return false;
  }
  const proto = Object.getPrototypeOf(val);
  return proto === Object.prototype || proto === null;
}

function assertExactKeys(obj, allowedSet, errCode) {
  if (!isPlainObject(obj)) {
    fail(errCode);
  }
  if (Object.getOwnPropertySymbols(obj).length > 0) {
    fail("ERR_FORBIDDEN_KEY");
  }
  const keys = Object.keys(obj);
  for (let i = 0; i < keys.length; i++) {
    const k = keys[i];
    if (FORBIDDEN_KEYS.has(k)) {
      fail("ERR_FORBIDDEN_KEY");
    }
    if (!allowedSet.has(k)) {
      fail("ERR_UNKNOWN_FIELD");
    }
  }
}

function safeJsonParse(rawString, maxBytes) {
  if (typeof rawString !== "string") {
    fail("ERR_INVALID_INPUT");
  }
  if (rawString.length > maxBytes) {
    fail("ERR_PAYLOAD_TOO_LARGE");
  }
  const bytes = textEncoder.encode(rawString);
  if (bytes.byteLength > maxBytes) {
    fail("ERR_PAYLOAD_TOO_LARGE");
  }
  try {
    return JSON.parse(rawString, function (key, value) {
      if (FORBIDDEN_KEYS.has(key)) {
        fail("ERR_FORBIDDEN_KEY");
      }
      return value;
    });
  } catch (err) {
    if (err instanceof WorkspaceError) {
      throw err;
    }
    fail("ERR_INVALID_JSON");
  }
}

function assertSafeId(val, errCode) {
  if (typeof val !== "string" || !ID_RE.test(val) || FORBIDDEN_KEYS.has(val)) {
    fail(errCode);
  }
}

function assertSafePort(val, errCode) {
  if (typeof val !== "string" || !PORT_RE.test(val) || FORBIDDEN_KEYS.has(val)) {
    fail(errCode);
  }
}

function extractPortName(entry) {
  if (typeof entry === "string") {
    return entry;
  }
  if (isPlainObject(entry)) {
    if (typeof entry.id === "string") return entry.id;
    if (typeof entry.name === "string") return entry.name;
    if (typeof entry.port === "string") return entry.port;
  }
  return null;
}

function normalizeCatalogDef(defId, def) {
  assertSafeId(defId, "ERR_INVALID_CATALOG");
  if (!isPlainObject(def)) {
    fail("ERR_INVALID_CATALOG");
  }

  let acceptsAnyInput = true;
  let validPorts = null; // null => port spec unconstrained beyond safe port check; Set => exact ports allowed

  if (Object.prototype.hasOwnProperty.call(def, "inType")) {
    const inType = def.inType;
    if (inType === null || inType === false || inType === "none" || inType === 0) {
      acceptsAnyInput = false;
      validPorts = new Set();
    } else if (Array.isArray(inType)) {
      if (inType.length === 0) {
        acceptsAnyInput = false;
        validPorts = new Set();
      }
    }
  }

  if (Object.prototype.hasOwnProperty.call(def, "inputs")) {
    const inputs = def.inputs;
    if (inputs === null || inputs === false) {
      acceptsAnyInput = false;
      validPorts = new Set();
    } else if (Array.isArray(inputs)) {
      validPorts = new Set();
      if (inputs.length === 0) {
        acceptsAnyInput = false;
      } else {
        for (let i = 0; i < inputs.length; i++) {
          const p = extractPortName(inputs[i]);
          if (p === null) {
            // Unrecognized array element shape; allow indexed string ports
            validPorts.add(String(i));
          } else {
            assertSafePort(p, "ERR_INVALID_CATALOG");
            validPorts.add(p);
          }
        }
      }
    } else if (isPlainObject(inputs)) {
      const keys = Object.keys(inputs);
      validPorts = new Set();
      if (keys.length === 0) {
        acceptsAnyInput = false;
      } else {
        for (let i = 0; i < keys.length; i++) {
          const k = keys[i];
          assertSafePort(k, "ERR_INVALID_CATALOG");
          validPorts.add(k);
        }
      }
    } else {
      fail("ERR_INVALID_CATALOG");
    }
  }

  return {
    id: defId,
    acceptsAnyInput,
    validPorts
  };
}

function buildCatalogIndex(catalog) {
  if (!catalog || (typeof catalog !== "object")) {
    fail("ERR_INVALID_CATALOG");
  }

  const map = new Map();

  if (catalog instanceof Map) {
    for (const [k, v] of catalog.entries()) {
      const id = typeof k === "string" ? k : (isPlainObject(v) && typeof v.id === "string" ? v.id : null);
      if (id === null || map.has(id)) {
        fail("ERR_INVALID_CATALOG");
      }
      map.set(id, normalizeCatalogDef(id, v));
    }
  } else if (Array.isArray(catalog)) {
    for (let i = 0; i < catalog.length; i++) {
      const item = catalog[i];
      if (!isPlainObject(item) || typeof item.id !== "string" || map.has(item.id)) {
        fail("ERR_INVALID_CATALOG");
      }
      map.set(item.id, normalizeCatalogDef(item.id, item));
    }
  } else if (isPlainObject(catalog)) {
    if (Array.isArray(catalog.items) || Array.isArray(catalog.definitions) || Array.isArray(catalog.nodes)) {
      const list = catalog.items || catalog.definitions || catalog.nodes;
      return buildCatalogIndex(list);
    }
    const keys = Object.keys(catalog);
    for (let i = 0; i < keys.length; i++) {
      const k = keys[i];
      if (FORBIDDEN_KEYS.has(k)) {
        fail("ERR_FORBIDDEN_KEY");
      }
      const item = catalog[k];
      if (!isPlainObject(item)) {
        fail("ERR_INVALID_CATALOG");
      }
      const id = typeof item.id === "string" ? item.id : k;
      if (id !== k || map.has(id)) {
        fail("ERR_INVALID_CATALOG");
      }
      map.set(id, normalizeCatalogDef(id, item));
    }
  } else {
    fail("ERR_INVALID_CATALOG");
  }

  if (map.size === 0) {
    fail("ERR_INVALID_CATALOG");
  }

  return map;
}

const ROOT_KEYS = new Set(["schema", "nodes", "edges", "groups"]);
const NODE_KEYS = new Set(["uid", "defId", "x", "y", "params"]);
const EDGE_KEYS = new Set(["id", "from", "to", "toPort"]);
const GROUP_KEYS = new Set(["id", "members", "collapsed"]);
const EMPTY_KEYS = new Set();

function normalizeCoord(n) {
  if (typeof n !== "number" || !Number.isFinite(n) || Math.abs(n) > MAX_COORD) {
    fail("ERR_INVALID_COORD");
  }
  return Object.is(n, -0) ? 0 : n;
}

function detectCycles(nodeUids, adjacency) {
  // Iterative 3-color DFS (0 = unvisited, 1 = visiting, 2 = visited) to avoid call stack overflow at 3000 nodes
  const state = new Map();
  for (let i = 0; i < nodeUids.length; i++) {
    state.set(nodeUids[i], 0);
  }

  for (let i = 0; i < nodeUids.length; i++) {
    const start = nodeUids[i];
    if (state.get(start) !== 0) continue;

    const stack = [[start, 0]];
    state.set(start, 1);

    while (stack.length > 0) {
      const frame = stack[stack.length - 1];
      const u = frame[0];
      const neighbors = adjacency.get(u);
      const idx = frame[1];

      if (idx < neighbors.length) {
        frame[1] = idx + 1;
        const v = neighbors[idx];
        const vState = state.get(v);
        if (vState === 1) {
          fail("ERR_CYCLE_DETECTED");
        }
        if (vState === 0) {
          state.set(v, 1);
          stack.push([v, 0]);
        }
      } else {
        state.set(u, 2);
        stack.pop();
      }
    }
  }
}

export function validateWorkspace(raw, catalog) {
  const catalogMap = buildCatalogIndex(catalog);

  const parsed = typeof raw === "string" ? safeJsonParse(raw, MAX_JSON_BYTES) : raw;
  assertExactKeys(parsed, ROOT_KEYS, "ERR_INVALID_ROOT");

  if (parsed.schema !== SCHEMA_VERSION) {
    fail("ERR_INVALID_SCHEMA");
  }
  if (!Array.isArray(parsed.nodes)) {
    fail("ERR_INVALID_NODES");
  }
  if (!Array.isArray(parsed.edges)) {
    fail("ERR_INVALID_EDGES");
  }
  if (!Array.isArray(parsed.groups)) {
    fail("ERR_INVALID_GROUPS");
  }

  if (parsed.nodes.length > MAX_NODES) {
    fail("ERR_TOO_MANY_NODES");
  }
  if (parsed.edges.length > MAX_EDGES) {
    fail("ERR_TOO_MANY_EDGES");
  }
  if (parsed.groups.length > MAX_GROUPS) {
    fail("ERR_TOO_MANY_GROUPS");
  }

  const nodeDefs = new Map();
  const nodeUids = [];
  const adjacency = new Map();
  const cleanNodes = [];

  for (let i = 0; i < parsed.nodes.length; i++) {
    const n = parsed.nodes[i];
    assertExactKeys(n, NODE_KEYS, "ERR_INVALID_NODE");

    assertSafeId(n.uid, "ERR_INVALID_NODE_UID");
    if (nodeDefs.has(n.uid)) {
      fail("ERR_DUPLICATE_NODE_UID");
    }

    assertSafeId(n.defId, "ERR_INVALID_DEF_ID");
    const def = catalogMap.get(n.defId);
    if (!def) {
      fail("ERR_UNKNOWN_DEF_ID");
    }

    const x = normalizeCoord(n.x);
    const y = normalizeCoord(n.y);

    if (Object.prototype.hasOwnProperty.call(n, "params") && n.params !== undefined) {
      assertExactKeys(n.params, EMPTY_KEYS, "ERR_NON_EMPTY_PARAMS");
    }

    nodeDefs.set(n.uid, def);
    nodeUids.push(n.uid);
    adjacency.set(n.uid, []);

    const cleanNode = {
      uid: n.uid,
      defId: n.defId,
      x,
      y
    };
    cleanNodes.push(cleanNode);
  }

  const edgeIds = new Set();
  const edgeSignatures = new Set();
  const cleanEdges = [];

  for (let i = 0; i < parsed.edges.length; i++) {
    const e = parsed.edges[i];
    assertExactKeys(e, EDGE_KEYS, "ERR_INVALID_EDGE");

    assertSafeId(e.id, "ERR_INVALID_EDGE_ID");
    if (edgeIds.has(e.id)) {
      fail("ERR_DUPLICATE_EDGE_ID");
    }
    edgeIds.add(e.id);

    assertSafeId(e.from, "ERR_INVALID_EDGE_ENDPOINT");
    assertSafeId(e.to, "ERR_INVALID_EDGE_ENDPOINT");

    if (!nodeDefs.has(e.from) || !nodeDefs.has(e.to)) {
      fail("ERR_MISSING_ENDPOINT");
    }
    if (e.from === e.to) {
      fail("ERR_CYCLE_DETECTED");
    }

    const targetDef = nodeDefs.get(e.to);
    if (!targetDef.acceptsAnyInput) {
      fail("ERR_INVALID_PORT");
    }

    const hasToPort = Object.prototype.hasOwnProperty.call(e, "toPort") && e.toPort !== undefined;
    let toPortVal;

    if (hasToPort) {
      assertSafePort(e.toPort, "ERR_INVALID_PORT");
      toPortVal = e.toPort;
      if (targetDef.validPorts !== null && !targetDef.validPorts.has(toPortVal)) {
        fail("ERR_INVALID_PORT");
      }
    } else if (targetDef.validPorts !== null) {
      // If catalog specifies multi-port named inputs without default, allow omission only when single port or "in"/"default" exists
      if (targetDef.validPorts.size > 1 && !targetDef.validPorts.has("default") && !targetDef.validPorts.has("in")) {
        fail("ERR_INVALID_PORT");
      }
    }

    const sig = `${e.from}\0${e.to}\0${hasToPort ? toPortVal : ""}`;
    if (edgeSignatures.has(sig)) {
      fail("ERR_DUPLICATE_EDGE");
    }
    edgeSignatures.add(sig);

    adjacency.get(e.from).push(e.to);

    const cleanEdge = hasToPort
      ? { id: e.id, from: e.from, to: e.to, toPort: toPortVal }
      : { id: e.id, from: e.from, to: e.to };
    cleanEdges.push(cleanEdge);
  }

  detectCycles(nodeUids, adjacency);

  const groupIds = new Set();
  const cleanGroups = [];

  for (let i = 0; i < parsed.groups.length; i++) {
    const g = parsed.groups[i];
    assertExactKeys(g, GROUP_KEYS, "ERR_INVALID_GROUP");

    assertSafeId(g.id, "ERR_INVALID_GROUP_ID");
    if (groupIds.has(g.id) || nodeDefs.has(g.id) || edgeIds.has(g.id)) {
      if (groupIds.has(g.id)) {
        fail("ERR_DUPLICATE_GROUP_ID");
      }
    }
    groupIds.add(g.id);

    if (typeof g.collapsed !== "boolean") {
      fail("ERR_INVALID_GROUP_COLLAPSED");
    }
    if (!Array.isArray(g.members)) {
      fail("ERR_INVALID_GROUP_MEMBERS");
    }
    if (g.members.length > MAX_NODES) {
      fail("ERR_TOO_MANY_GROUP_MEMBERS");
    }

    const seenMembers = new Set();
    const cleanMembers = [];

    for (let j = 0; j < g.members.length; j++) {
      const m = g.members[j];
      assertSafeId(m, "ERR_INVALID_GROUP_MEMBER");
      if (!nodeDefs.has(m)) {
        fail("ERR_MISSING_GROUP_MEMBER");
      }
      if (seenMembers.has(m)) {
        fail("ERR_DUPLICATE_GROUP_MEMBER");
      }
      seenMembers.add(m);
      cleanMembers.push(m);
    }

    cleanMembers.sort();

    cleanGroups.push({
      id: g.id,
      members: cleanMembers,
      collapsed: g.collapsed
    });
  }

  cleanNodes.sort((a, b) => (a.uid < b.uid ? -1 : a.uid > b.uid ? 1 : 0));
  cleanEdges.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  cleanGroups.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

  return {
    schema: SCHEMA_VERSION,
    nodes: cleanNodes,
    edges: cleanEdges,
    groups: cleanGroups
  };
}

const B64URL_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
const B64URL_LOOKUP = new Int8Array(128).fill(-1);
for (let i = 0; i < B64URL_ALPHABET.length; i++) {
  B64URL_LOOKUP[B64URL_ALPHABET.charCodeAt(i)] = i;
}

function bytesToBase64Url(bytes) {
  const len = bytes.length;
  let out = "";
  let i = 0;
  for (; i + 2 < len; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2];
    out +=
      B64URL_ALPHABET[(n >> 18) & 63] +
      B64URL_ALPHABET[(n >> 12) & 63] +
      B64URL_ALPHABET[(n >> 6) & 63] +
      B64URL_ALPHABET[n & 63];
  }
  const rem = len - i;
  if (rem === 1) {
    const n = bytes[i];
    out += B64URL_ALPHABET[(n >> 2) & 63] + B64URL_ALPHABET[(n << 4) & 63];
  } else if (rem === 2) {
    const n = (bytes[i] << 8) | bytes[i + 1];
    out +=
      B64URL_ALPHABET[(n >> 10) & 63] +
      B64URL_ALPHABET[(n >> 4) & 63] +
      B64URL_ALPHABET[(n << 2) & 63];
  }
  return out;
}

function base64UrlToBytes(b64) {
  const len = b64.length;
  if (len === 0 || len % 4 === 1 || !B64URL_RE.test(b64)) {
    fail("ERR_INVALID_BASE64URL");
  }

  const rem = len % 4;
  const outLen = Math.floor((len * 3) / 4);
  const out = new Uint8Array(outLen);

  let outIdx = 0;
  let i = 0;
  const fullEnd = len - rem;

  for (; i < fullEnd; i += 4) {
    const c0 = B64URL_LOOKUP[b64.charCodeAt(i)];
    const c1 = B64URL_LOOKUP[b64.charCodeAt(i + 1)];
    const c2 = B64URL_LOOKUP[b64.charCodeAt(i + 2)];
    const c3 = B64URL_LOOKUP[b64.charCodeAt(i + 3)];
    const n = (c0 << 18) | (c1 << 12) | (c2 << 6) | c3;
    out[outIdx++] = (n >> 16) & 255;
    out[outIdx++] = (n >> 8) & 255;
    out[outIdx++] = n & 255;
  }

  if (rem === 2) {
    const c0 = B64URL_LOOKUP[b64.charCodeAt(i)];
    const c1 = B64URL_LOOKUP[b64.charCodeAt(i + 1)];
    // Strict canonical base64url check: trailing 4 unused bits must be zero
    if ((c1 & 0x0f) !== 0) {
      fail("ERR_INVALID_BASE64URL");
    }
    out[outIdx++] = ((c0 << 2) | (c1 >> 4)) & 255;
  } else if (rem === 3) {
    const c0 = B64URL_LOOKUP[b64.charCodeAt(i)];
    const c1 = B64URL_LOOKUP[b64.charCodeAt(i + 1)];
    const c2 = B64URL_LOOKUP[b64.charCodeAt(i + 2)];
    // Strict canonical base64url check: trailing 2 unused bits must be zero
    if ((c2 & 0x03) !== 0) {
      fail("ERR_INVALID_BASE64URL");
    }
    const n = (c0 << 10) | (c1 << 4) | (c2 >> 2);
    out[outIdx++] = (n >> 8) & 255;
    out[outIdx++] = n & 255;
  }

  return out;
}

export function encodeShare(workspace, catalog) {
  const sanitized = validateWorkspace(workspace, catalog);
  const json = JSON.stringify(sanitized);
  const utf8 = textEncoder.encode(json);
  const encoded = SHARE_PREFIX + bytesToBase64Url(utf8);
  if (encoded.length > MAX_SHARE_CHARS) {
    fail("ERR_SHARE_TOO_LARGE");
  }
  return encoded;
}

export function decodeShare(fragment, catalog) {
  if (typeof fragment !== "string") {
    fail("ERR_INVALID_SHARE_FRAGMENT");
  }
  const normalized = fragment.startsWith("#") ? fragment.slice(1) : fragment;
  if (normalized.length > MAX_SHARE_CHARS) {
    fail("ERR_SHARE_TOO_LARGE");
  }
  if (!normalized.startsWith(SHARE_PREFIX)) {
    fail("ERR_INVALID_SHARE_PREFIX");
  }
  const payload = normalized.slice(SHARE_PREFIX.length);
  const bytes = base64UrlToBytes(payload);
  if (bytes.byteLength > MAX_JSON_BYTES) {
    fail("ERR_PAYLOAD_TOO_LARGE");
  }
  let json;
  try {
    json = textDecoder.decode(bytes);
  } catch {
    fail("ERR_INVALID_UTF8");
  }
  return validateWorkspace(json, catalog);
}