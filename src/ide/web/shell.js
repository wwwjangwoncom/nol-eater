// NOL IDE shell. Real CodeMirror 6 when ./vendor/editor.bundle.js loads;
// otherwise a plain textarea fallback (clearly not CodeMirror). No CDN, no inline style,
// untrusted strings only via textContent, session token kept in memory only.
import { createSessionRecovery } from "./session_restore.js";
const $ = (id) => document.getElementById(id);
let recovery = null; // opt-in session recovery (session_restore.js), created in init
const sessionTouch = () => { if (recovery) recovery.touch(); };
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || "");
const TERM_MAX_CHARS = 200000;
const TERM_MAX_MS = 10 * 60 * 1000;
const TERM_MAX_ERRORS = 5;

const state = {
  token: "",
  workspace: "",
  sessionPromise: null,
  tabs: new Map(), // path -> tab
  active: "",
  ed: null, // editor facade
  innovations: null,
  innovationsMounted: false,
  diags: { file: new Map(), terminal: [] },
  term: { running: false, id: "", text: "" },
  palette: { mode: "files", items: [], index: 0, seq: 0, opener: null, timer: 0 },
  startedWorkspace: false,
};

/* ---------- status + api ---------- */
function notify(message, kind = "info") {
  const el = $("status-message");
  if (!el) return;
  el.textContent = String(message);
  el.dataset.kind = kind;
  if (!state.startedWorkspace) { const welcome = $("welcome-status"); if(welcome) welcome.textContent=String(message); }
}

const sessionFromFragment = new URLSearchParams(location.hash.slice(1)).get("session");
if (sessionFromFragment) {
  history.replaceState(null, "", location.pathname + location.search);
  if (/^[A-Za-z0-9_-]{40,80}$/.test(sessionFromFragment)) state.token = sessionFromFragment;
  try { if (state.token) sessionStorage.setItem("nol-session", state.token); } catch (_) {}
} else {
  try { const t = sessionStorage.getItem("nol-session") || ""; if (/^[A-Za-z0-9_-]{40,80}$/.test(t)) state.token=t; } catch (_) {}
}
async function ensureSession() {
  if (!state.token) throw new Error("Launch URL with session token required. Start the local IDE server.");
  if (!state.sessionPromise) {
    state.sessionPromise = fetch("/api/session", { headers: { Accept: "application/json", "X-NOL-Session": state.token }, cache: "no-store", redirect:"error" })
      .then(async (r) => {
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.workspace) throw new Error(d.error || "Session unavailable");
        state.workspace = d.workspace || "";
        return d;
      })
      .catch((e) => { state.sessionPromise = null; throw e; });
  }
  return state.sessionPromise;
}

async function api(path, options = {}) {
  if(typeof path !== "string" || !path.startsWith("/api/") || path.includes("\\")) throw new Error("Invalid local API path");
  await ensureSession();
  const init = { cache: "no-store", ...options, redirect:"error", mode:"same-origin" };
  const headers = new Headers(options.headers || {});
  headers.set("X-NOL-Session", state.token);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (init.body && typeof init.body === "object" && !(init.body instanceof FormData) &&
      !(init.body instanceof Blob) && !(init.body instanceof URLSearchParams) && !(init.body instanceof ArrayBuffer)) {
    init.body = JSON.stringify(init.body);
  }
  if (typeof init.body === "string" && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  init.headers = headers;
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch (_e) { data = null; }
  if (!res.ok || (data && data.error)) {
    const err = new Error((data && data.error) || `Request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}
const q = (s) => encodeURIComponent(s);
api.notify = notify;
api.openFile = (path, pos) => openFile(path, pos);
Object.defineProperty(api, "session", { get: () => ({ workspace: state.workspace }) });

const baseName = (p) => String(p).split("/").pop() || String(p);

/* ---------- editor facades ---------- */
function extOf(path) {
  const b = baseName(path); const i = b.lastIndexOf(".");
  return i > 0 ? b.slice(i + 1).toLowerCase() : "";
}

function makeCodeMirrorFacade(mod, host) {
  let cur = { path: "" };
  const ed = new mod.NolEditor(host, {
    label: "Code editor",
    onChange: () => onEditorChange(),
    onSelection: (info) => onSelection(info),
    onSave: () => saveActive(),
  });
  ed.setState(ed.createState("", "", true));
  host.addEventListener("scroll", sessionTouch, true); // scroll does not bubble
  return {
    kind: "codemirror6",
    blank() { ed.setState(ed.createState("", "", true)); cur = { path: "" }; },
    load(tab) {
      if (!tab.cm) tab.cm = ed.createState(tab.text, tab.path);
      ed.setState(tab.cm); cur = tab;
      ed.setScroll(tab.scroll ? tab.scroll.top : 0, tab.scroll ? tab.scroll.left : 0);
    },
    capture(tab) { if (cur === tab && tab) { tab.cm = ed.state; tab.scroll = ed.scrollPos(); } },
    // Session recovery: real EditorSelection ranges + viewport scroll of any tab.
    snapshot(tab) {
      const live = cur === tab; const sc = live ? ed.scrollPos() : (tab.scroll || { top: 0, left: 0 });
      const st = live ? ed.state : tab.cm;
      return { selection: st ? ed.rangesOf(st) : [{ anchor: 0, head: 0 }], scrollTop: sc.top, scrollLeft: sc.left };
    },
    prepare(tab, ranges, scroll) { tab.cm = ed.createState(tab.text, tab.path, false, ranges); tab.scroll = { top: scroll.top, left: scroll.left }; },
    text: () => ed.getText(),
    selection: () => ed.selectionInfo(),
    replaceText: text => ed.view.dispatch({changes:{from:0,to:ed.view.state.doc.length,insert:text}}),
    sameAs(text) { const d = ed.state.doc; return d.length === text.length && d.toString() === text; },
    focus: () => ed.focus(), undo: () => ed.undo(), redo: () => ed.redo(),
    goTo: (l, c) => ed.goTo(l, c),
    setQuery: (s, r) => ed.setQuery(s, r),
    next: () => ed.findNext(), replaceOne: () => ed.replaceNext(), replaceAll: () => ed.replaceAll(),
    langName: (p) => mod.languageNameFor(p),
  };
}

function makeTextareaFacade(ta) {
  const gutter = $("line-gutter"); const overlay = $("syntax-overlay");
  let cur = null; let raf = 0; let query = ""; let replacement = "";
  const KW = /^(?:and|as|async|await|break|case|catch|class|const|continue|def|default|del|elif|else|except|export|finally|for|from|function|if|import|in|is|lambda|let|new|not|or|pass|raise|return|try|var|while|with|yield|true|false|null|None|True|False)$/;
  const TOK = /(\/\/.*|#.*|\/\*[\s\S]*?\*\/)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(\b\d[\d_.]*\b)|([A-Za-z_]\w*)/g;
  function lineNodes(line, highlight) {
    const frag = document.createDocumentFragment();
    const push = (t, cls) => {
      if (!t) return;
      if (!cls) { frag.append(document.createTextNode(t)); return; }
      const s = document.createElement("span"); s.className = cls; s.textContent = t; frag.append(s);
    };
    if (!highlight) { push(line); return frag; }
    let last = 0; TOK.lastIndex = 0; let m;
    while ((m = TOK.exec(line))) {
      push(line.slice(last, m.index));
      if (m[1]) push(m[0], "token-comment");
      else if (m[2]) push(m[0], "token-string");
      else if (m[3]) push(m[0], "token-number");
      else push(m[0], KW.test(m[0]) ? "token-keyword" : "");
      last = m.index + m[0].length;
    }
    push(line.slice(last));
    return frag;
  }
  function render() {
    raf = 0;
    const lines = ta.value.split("\n");
    const hl = ta.value.length < 200000 && ["js", "mjs", "cjs", "jsx", "ts", "tsx", "py", "json", "css", "html", "md"].includes(extOf(cur ? cur.path : ""));
    const ov = document.createDocumentFragment(); const gu = document.createDocumentFragment();
    lines.forEach((l, i) => {
      const o = document.createElement("span"); o.className = "line";
      o.append(lineNodes(l, hl)); if (!l) o.append(document.createTextNode(" "));
      ov.append(o);
      const g = document.createElement("span"); g.className = "line"; g.textContent = String(i + 1); gu.append(g);
    });
    overlay.replaceChildren(ov); gutter.replaceChildren(gu); sync();
  }
  function sync() { overlay.scrollTop = ta.scrollTop; overlay.scrollLeft = ta.scrollLeft; gutter.scrollTop = ta.scrollTop; }
  const schedule = () => { if (!raf) raf = requestAnimationFrame(render); };
  function info() {
    const before = ta.value.slice(0, ta.selectionStart).split("\n");
    return { line: before.length, column: before[before.length - 1].length + 1, ranges: 1 };
  }
  ta.addEventListener("input", () => { schedule(); onEditorChange(); onSelection(info()); });
  ta.addEventListener("scroll", () => { sync(); sessionTouch(); });
  ["keyup", "click", "select"].forEach((ev) => ta.addEventListener(ev, () => onSelection(info())));
  const find = (fromEnd) => {
    if (!query) return -1;
    const hay = ta.value.toLowerCase(); const needle = query.toLowerCase();
    let i = hay.indexOf(needle, fromEnd);
    if (i < 0) i = hay.indexOf(needle, 0);
    return i;
  };
  return {
    kind: "textarea-fallback",
    blank() { ta.value = ""; ta.readOnly = true; cur = null; schedule(); },
    load(tab) {
      ta.readOnly = false; ta.value = tab.text; cur = tab;
      const s = tab.sel || { start: 0, end: 0, dir: "none" }; const n = ta.value.length;
      ta.setSelectionRange(Math.min(s.start, n), Math.min(s.end, n), s.dir || "none");
      ta.scrollTop = tab.scroll ? tab.scroll.top : 0; ta.scrollLeft = tab.scroll ? tab.scroll.left : 0; schedule();
    },
    capture(tab) {
      if (cur === tab && tab) {
        tab.text = ta.value; tab.sel = { start: ta.selectionStart, end: ta.selectionEnd, dir: ta.selectionDirection };
        tab.scroll = { top: ta.scrollTop, left: ta.scrollLeft };
      }
    },
    // Session recovery: textarea fallback has a single range.
    snapshot(tab) {
      const live = cur === tab;
      const s = live ? { start: ta.selectionStart, end: ta.selectionEnd, dir: ta.selectionDirection } : (tab.sel || { start: 0, end: 0, dir: "none" });
      const sc = live ? { top: ta.scrollTop, left: ta.scrollLeft } : (tab.scroll || { top: 0, left: 0 });
      const back = s.dir === "backward";
      return { selection: [{ anchor: back ? s.end : s.start, head: back ? s.start : s.end }], scrollTop: Math.round(sc.top), scrollLeft: Math.round(sc.left) };
    },
    prepare(tab, ranges, scroll) {
      const r = ranges[ranges.length-1] || { anchor: 0, head: 0 }; const n = tab.text.length;
      const a = Math.min(r.anchor, n); const h = Math.min(r.head, n);
      tab.sel = { start: Math.min(a, h), end: Math.max(a, h), dir: h < a ? "backward" : "forward" };
      tab.scroll = { top: scroll.top, left: scroll.left };
    },
    text: () => ta.value,
    selection: info,
    replaceText(text) { ta.setRangeText(text,0,ta.value.length,"end"); ta.dispatchEvent(new Event("input")); },
    sameAs: (t) => ta.value === t,
    focus: () => ta.focus(),
    // Native textarea undo is shared by all tabs: cannot give per-buffer history.
    undo() { ta.focus(); document.execCommand("undo"); }, redo() { ta.focus(); document.execCommand("redo"); },
    goTo(l, c = 1) {
      const lines = ta.value.split("\n"); const n = Math.min(Math.max(1, l), lines.length);
      let pos = 0; for (let i = 0; i < n - 1; i++) pos += lines[i].length + 1;
      pos += Math.min(Math.max(0, c - 1), lines[n - 1].length);
      ta.focus(); ta.setSelectionRange(pos, pos);
      ta.scrollTop = Math.max(0, (n - 3) * 24); sync(); onSelection(info());
    },
    setQuery(s, r) { query = s; replacement = r; },
    next() { const i = find(ta.selectionEnd); if (i < 0) return false; ta.focus(); ta.setSelectionRange(i, i + query.length); return true; },
    replaceOne() {
      if (!query) return false;
      if (ta.value.slice(ta.selectionStart, ta.selectionEnd).toLowerCase() !== query.toLowerCase()) return this.next();
      ta.setRangeText(replacement, ta.selectionStart, ta.selectionEnd, "end");
      ta.dispatchEvent(new Event("input")); return this.next();
    },
    replaceAll() {
      if (!query) return false;
      const re = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      ta.value = ta.value.replace(re, () => replacement);
      ta.dispatchEvent(new Event("input")); return true;
    },
    langName: () => "Plain text",
  };
}

async function mountEditor() {
  const ta = $("editor");
  const code = ta && ta.parentElement;
  try {
    const mod = await import("./vendor/editor.bundle.js");
    if (!mod || !mod.NolEditor) throw new Error("bundle missing NolEditor");
    const host = document.createElement("div");
    host.className = "editor cm-host"; // reuse absolute-fill layout of the textarea
    host.dataset.testid = "editor"; host.dataset.editor = "codemirror6";
    // textarea becomes a hidden fallback; the real editor takes the #editor id (skip link target)
    ta.id = "editor-fallback"; ta.hidden = true; ta.setAttribute("aria-hidden", "true"); ta.tabIndex = -1;
    host.id = "editor";
    $("syntax-overlay").hidden = true; $("line-gutter").hidden = true;
    code.append(host);
    state.ed = makeCodeMirrorFacade(mod, host);
    host.querySelector(".cm-content")?.setAttribute("aria-describedby", "editor-keyboard-hint");
    document.querySelector(".skip-link")?.addEventListener("click", (e) => { e.preventDefault(); state.ed.focus(); });
    // Explicit keyboard exit: Escape arms; only the very next key may be Tab, which moves to the Exit editor button.
    let escArmed = false;
    host.addEventListener("keydown", (e) => {
      const armed = escArmed; escArmed = false;
      if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "Escape") { escArmed = true; return; }
      if (armed && e.key === "Tab" && !e.shiftKey) {
        const b = $("exit-editor");
        if (b && !b.hidden && !b.disabled) { e.preventDefault(); e.stopPropagation(); b.focus(); }
      }
    }, true);
    host.addEventListener("focusout", () => { escArmed = false; });

    return true;
  } catch (err) {
    ta.dataset.testid = "editor-fallback"; ta.dataset.editor = "textarea-fallback";
    $("editor-keyboard-hint").textContent = "Plain textarea fallback. Tab moves to Exit editor; Enter there moves focus to Diagnostics.";
    state.ed = makeTextareaFacade(ta);
    state.ed.blank();
    notify("CodeMirror bundle unavailable: using plain textarea fallback (no multi-cursor, per-tab undo).", "warn");
    return false;
  }
}

/* ---------- tabs / buffers ---------- */
function activeTab() { return state.tabs.get(state.active) || null; }

function onEditorChange() {
  const tab = activeTab(); if (!tab) return;
  sessionTouch();
  const dirty = !state.ed.sameAs(tab.saved);
  if (dirty !== tab.dirty) { tab.dirty = dirty; renderTabs(); markTree(); refreshToolbar(); }
  if (dirty) scheduleAutosave(tab); else cancelAutosave(tab);
}

function onSelection(info) {
  sessionTouch();
  const tab = activeTab();
  const ls = $("language-status");
  if (tab && info) {
    const extra = info.ranges > 1 ? ` · ${info.ranges} selections` : "";
    ls.textContent = `${tab.language} · Ln ${info.line}, Col ${info.column}${extra}`;
    markDiagnosticLine(info.line);
  }
}

function refreshToolbar() {
  const tab = activeTab(); const has = !!tab;
  ["save-file", "undo", "redo", "find-toggle", "close-tab"].forEach((id) => { $(id).disabled = !has; });
  $("active-file").textContent = has ? `${tab.path}${tab.dirty ? " (unsaved)" : ""}${tab.conflict ? " (conflict)" : ""}` : "No file open";
  if (!has) $("language-status").textContent = "Plain text";
}

function renderTabs() {
  const host = $("editor-tabs");
  const frag = document.createDocumentFragment();
  for (const tab of state.tabs.values()) {
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", "tab"); b.dataset.path = tab.path;
    b.className = (tab.path === state.active ? "active" : "") + (tab.dirty ? " dirty" : "");
    b.setAttribute("aria-selected", String(tab.path === state.active));
    b.tabIndex = tab.path === state.active ? 0 : -1;
    b.title = tab.path + (tab.dirty ? " (unsaved)" : "");
    b.textContent = baseName(tab.path);
    frag.append(b);
  }
  host.replaceChildren(frag);
}

function markTree() {
  document.querySelectorAll("#file-tree .node-row[data-type=file]").forEach((b) => {
    const t = state.tabs.get(b.dataset.path);
    b.classList.toggle("active", b.dataset.path === state.active);
    b.classList.toggle("dirty", !!(t && t.dirty));
  });
}

function activate(path) {
  const prev = activeTab();
  if (prev) state.ed.capture(prev);
  const tab = state.tabs.get(path);
  state.active = tab ? path : "";
  if (tab) state.ed.load(tab); else state.ed.blank();
  renderTabs(); markTree(); refreshToolbar(); renderDiagnostics();
  if (tab) { updateLanguage(tab); }
  sessionTouch();
  return tab;
}

async function updateLanguage(tab) {
  if (!tab.language) tab.language = state.ed.langName(tab.path);
  onSelection({ line: 1, column: 1, ranges: 1 });
  try {
    const d = await api(`/api/language?path=${q(tab.path)}`);
    if (d && d.language) {
      tab.language = d.backend ? `${d.language} (${d.backend})` : d.language;
      if (state.active === tab.path) $("language-status").textContent = tab.language;
    }
  } catch (_e) { /* keep local label */ }
}

async function openFile(path, pos) {
  if (!path) return null;
  await ensureSession().catch(() => {});
  showWorkspace();
  let tab = state.tabs.get(path);
  if (pos?.connection && tab && (tab.dirty || tab.saving || tabText(tab)!==tab.saved)) { notify('Verified snapshot jump held: unsaved buffer','warn'); return null; }
  if (!tab || pos?.connection) {
    try {
      const connected=pos?.connection;
      const d = await api(`/api/file?path=${q(path)}`+(connected?`&line=${q(pos.line)}&column=${q(pos.column)}`:''),connected?{headers:{'X-NOL-Connection':connected}}:{});
      if(tab && connected && tab.sha!==d.sha256){notify('Verified snapshot jump held: open buffer differs from verified source','warn');return null;}
      if(!tab){
      tab = { path: d.path || path, text: d.text ?? "", saved: d.text ?? "", sha: d.sha256 || "", dirty: false, conflict: false, saving: false, language: state.ed.langName(path) };
      state.tabs.set(tab.path, tab);
      path = tab.path;
      }
    } catch (e) { notify(`Cannot open ${path}: ${e.message}`, "error"); return null; }
  }
  activate(path);
  loadDiagnostics(path);
  if (pos && pos.line) state.ed.goTo(pos.line, pos.column || 1); else state.ed.focus();
  return tab;
}

function closeTab(path) {
  const tab = state.tabs.get(path); if (!tab) return;
  if (tab.saving) { notify(`${tab.path} is still saving; close held until it finishes.`, "warn"); return; }
  if (path === state.active) state.ed.capture(tab);
  if (path === state.active) tab.dirty = !state.ed.sameAs(tab.saved);
  if (tab.dirty && !window.confirm(`Discard unsaved changes to ${tab.path}?`)) return;
  cancelAutosave(tab);
  const order = [...state.tabs.keys()]; const i = order.indexOf(path);
  state.tabs.delete(path); state.diags.file.delete(path);
  if (path === state.active) {
    const next = order[i + 1] || order[i - 1];
    state.active = ""; activate(next && state.tabs.has(next) ? next : "");
    if (next) state.ed.focus();
  } else { renderTabs(); markTree(); }
  renderDiagnostics(); sessionTouch();
}

/* ---------- save / conflict ---------- */
const AUTOSAVE_MS = 600;
const validSha = value => typeof value==="string" && /^[a-f0-9]{64}$/.test(value);
/* Current buffer of any tab: live editor if active, else its captured CM state / stored text. */
function tabText(tab) {
  if (tab.path === state.active) return state.ed.text();
  return tab.cm && tab.cm.doc ? tab.cm.doc.toString() : tab.text;
}
const isDirty = (tab) => tabText(tab) !== tab.saved;
const autosaveOn = () => !!$("autosave-toggle")?.checked;
function cancelAutosave(tab) { if (tab && tab.autoTimer) { clearTimeout(tab.autoTimer); tab.autoTimer = 0; } }
function scheduleAutosave(tab) {
  cancelAutosave(tab);
  if (!tab || !autosaveOn() || tab.conflict || tab.recovered || state.tabs.get(tab.path) !== tab) return;
  tab.autoTimer = setTimeout(() => {
    tab.autoTimer = 0;
    // If a save is in flight, its completion reschedules when the buffer is still dirty.
    if (!autosaveOn() || tab.saving || tab.conflict || tab.recovered || state.tabs.get(tab.path) !== tab || !isDirty(tab)) return;
    saveTab(tab, true);
  }, AUTOSAVE_MS);
}

function saveActive() {
  const tab = activeTab();
  if (!tab) { notify("No file to save", "warn"); return Promise.resolve(false); }
  return saveTab(tab, false);
}

async function saveTab(tab, auto) {
  if (tab.saving) return false;
  cancelAutosave(tab);
  const text = tabText(tab);
  tab.saving = true; if (!auto) notify(`Saving ${tab.path}...`);
  let ok = false;
  try {
    let res;
    try {
      res = await postSave(tab, text, tab.sha);
    } catch (e) {
      if (!(e.status === 409 || /conflict|sha|changed|modified/i.test(e.message))) throw e;
      tab.conflict = true; refreshToolbar();
      if (auto) { notify(`Autosave paused: ${tab.path} changed on disk. Draft kept; press Save to resolve.`, "error"); return false; }
      // Bind any explicit overwrite decision to the exact observed disk revision.
      const observed = await api(`/api/file?path=${q(tab.path)}`);
      if (!validSha(observed?.sha256)) throw new Error("Disk revision receipt missing or invalid");
      if (state.tabs.get(tab.path)!==tab || tabText(tab)!==text) {
        notify(`Conflict: ${tab.path} draft changed before review. New edits retained.`,"warn"); return false;
      }
      if (window.confirm(`${tab.path} changed on disk since you opened it.\nCurrent disk SHA-256: ${observed.sha256}\nOK = overwrite this exact revision with your draft.\nCancel = other options.`)) {
        if(state.tabs.get(tab.path)!==tab || tabText(tab)!==text) { notify("Overwrite canceled: new draft retained","warn"); return false; }
        res = await postSave(tab, text, observed.sha256);
      } else if (window.confirm("Reload the reviewed disk version and discard your draft? Cancel keeps your draft unsaved.")) {
        const disk = await api(`/api/file?path=${q(tab.path)}`);
        if (state.tabs.get(tab.path) !== tab || tabText(tab) !== text || disk?.sha256 !== observed.sha256) {
          notify(`Reload canceled: ${tab.path} disk or draft changed during review. New edits retained.`, "warn");
          return false;
        }
        tab.text = disk.text ?? ""; tab.saved = tab.text; tab.sha = disk.sha256 || ""; tab.cm = null; tab.dirty = false; tab.conflict = false; tab.recovered = false;
        cancelAutosave(tab);
        if (tab.path === state.active) state.ed.load(tab);
        renderTabs(); markTree(); refreshToolbar(); sessionTouch();
        notify(`Reloaded ${tab.path} from disk`, "warn"); return false;
      } else { notify(`Conflict on ${tab.path}: draft kept, not saved`, "error"); return false; }
    }
    const sha = res?.sha256;
    if (!validSha(sha)) { tab.conflict=true; refreshToolbar(); throw new Error("Save receipt SHA missing or invalid; review disk before retry"); }
    tab.sha = sha; tab.saved = text; tab.conflict = false; tab.recovered = false;
    tab.dirty = isDirty(tab);
    ok = true;
    renderTabs(); markTree(); refreshToolbar();
    notify(`${auto ? "Autosaved" : "Saved"} ${tab.path}`);
    window.dispatchEvent(new CustomEvent("nol:did-save", { detail: { path: tab.path } }));
    loadDiagnostics(tab.path); gitRefresh();
    return true;
  } catch (e) { notify(`${auto ? "Autosave" : "Save"} failed: ${e.message}`, "error"); return false; }
  finally {
    tab.saving = false;
    if (ok && tab.dirty) scheduleAutosave(tab); // edited mid-save; failures/conflicts never retry
  }
}
function postSave(tab, text, expected) {
  return api("/api/file", { method: "POST", body: JSON.stringify({ path: tab.path, text, expected_sha256: expected }) });
}

/* ---------- diagnostics ---------- */
async function loadDiagnostics(path) {
  try {
    const d = await api(`/api/diagnostics?path=${q(path)}`);
    state.diags.file.set(path, (d.diagnostics || []).map((x) => ({ ...x, path: x.path || path })));
  } catch (e) { state.diags.file.set(path, [{path,line:1,column:1,message:"Diagnostics unavailable: "+e.message}]); }
  renderDiagnostics();
}

function renderDiagnostics() {
  const list = $("diagnostics-list");
  const all = [...(state.diags.file.get(state.active) || []), ...state.diags.terminal];
  const frag = document.createDocumentFragment();
  if (!all.length) {
    const li = document.createElement("li"); li.className = "muted"; li.textContent = "No diagnostics"; frag.append(li);
  }
  for (const d of all) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button"; b.className = "node-row";
    b.dataset.path = d.path || state.active; b.dataset.line = String(d.line || 1); b.dataset.column = String(d.column || 1);
    b.textContent = `${b.dataset.path}:${b.dataset.line}:${b.dataset.column} ${d.message || ""}`;
    li.append(b); frag.append(li);
  }
  list.replaceChildren(frag);
  markDiagnosticLine(state.line);
}

function markDiagnosticLine(line) {
  const cur = line || 0; state.line = cur;
  $("diagnostics-list").querySelectorAll("button[data-line]").forEach((b) => {
    const on = cur && b.dataset.path === state.active && Number(b.dataset.line) === cur;
    b.classList.toggle("active", !!on);
    if (on) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  });
}

/* ---------- tree ---------- */
async function loadDir(path, ul) {
  ul.setAttribute("aria-busy", "true");
  try {
    const d = await api(`/api/tree?path=${q(path)}`);
    const frag = document.createDocumentFragment();
    for (const e of d.entries || []) {
      const li = document.createElement("li"); li.setAttribute("role", "none");
      const b = document.createElement("button");
      b.type = "button"; b.className = "node-row"; b.dataset.path = e.path; b.dataset.type = e.type;
      b.setAttribute("role", "treeitem");
      b.textContent = (e.type === "directory" ? "▸ " : "") + e.name;
      if (e.type === "directory") { b.setAttribute("aria-expanded", "false"); }
      li.append(b); frag.append(li);
    }
    ul.replaceChildren(frag); ul.dataset.loaded = "1";
    markTree();
  } catch (e) { notify(`Cannot list ${path || "workspace"}: ${e.message}`, "error"); }
  finally { ul.removeAttribute("aria-busy"); }
}

async function toggleDir(btn) {
  const li = btn.parentElement; let sub = li.querySelector(":scope > ul");
  const open = btn.getAttribute("aria-expanded") === "true";
  if (open) { btn.setAttribute("aria-expanded", "false"); btn.textContent = btn.textContent.replace(/^▾/, "▸"); if (sub) sub.hidden = true; return; }
  btn.setAttribute("aria-expanded", "true"); btn.textContent = btn.textContent.replace(/^▸/, "▾");
  if (!sub) { sub = document.createElement("ul"); sub.className = "tree"; sub.setAttribute("role", "group"); li.append(sub); }
  sub.hidden = false;
  if (!sub.dataset.loaded) await loadDir(btn.dataset.path, sub);
}

/* ---------- language services (saved-file symbols, buffer formatting/definition) ---------- */
async function formatDocument() {
  const t=activeTab(); if(!t)return notify("Open a file to format","warn");
  if(/\.(?:[cm]?js|jsx|ts|tsx|html?|css|rs)$/i.test(t.path))return lspFormatPreview();
  const text=state.ed.text();
  try { const r=await api("/api/language",{method:"POST",body:{action:"format",path:t.path,text}});
    if(activeTab()!==t || state.ed.text()!==text)return notify("Buffer changed; format result not applied","warn");
    if(r.status!=="PASS" && r.status!=="OK" && !r.changed)return notify(r.reason||"Formatter did not return a verified change","warn");
    if(r.changed && typeof r.text==="string"){state.ed.replaceText(r.text);notify("Format applied to buffer, not saved");}
    else notify(r.reason||"No formatting change");
  }catch(e){notify("Format: "+e.message,"error");}
}
async function goDefinition(){
  const t=activeTab();if(!t)return notify("Open a file to find a definition","warn");
  const text=state.ed.text(), pos=state.ed.selection();
  try{const r=await api("/api/language",{method:"POST",body:{action:"definition",path:t.path,text,line:pos.line,column:pos.column}});
    if(activeTab()!==t||state.ed.text()!==text)return notify("Buffer changed; definition not applied","warn");
    const d=r.definitions||[]; if(d.length!==1)return notify(d.length? "Multiple definitions: use saved-file symbol search":"No verified local definition","warn");
    await openFile(d[0].path||t.path,{line:d[0].line,column:d[0].column});
  }catch(e){notify("Definition: "+e.message,"error");}
}
async function lspContext(action,extra={}) {
  const tab=activeTab(); if(!tab || !/\.(pyi?|js|jsx|mjs|cjs|ts|tsx|html?|css|rs)$/i.test(tab.path)) {notify("Open a supported source file for trusted LSP","warn");return null;}
  const text=state.ed.text(), p=state.ed.selection(), row=text.split("\n")[p.line-1]||"";
  // CodeMirror positions use UTF-16; backend UI offset is Unicode codepoints.
  const column=Array.from(row.slice(0,Math.max(0,p.column-1))).length+1;
  const data=await api("/api/lsp",{method:"POST",body:{action,path:tab.path,text,line:p.line,column,...extra}});
  if(activeTab()!==tab || state.ed.text()!==text){notify("Buffer changed; LSP result discarded","warn");return null;}
  if(data.status!=="OK"){notify(data.reason||"Local language server unavailable","warn");return null;}
  return {data,tab,text,p};
}
function showLspResults(items){
  openPalette("lsp-results");state.palette.lspItems=items;renderPalette(items);
}
async function lspDefinition(){
  try{const ctx=await lspContext("definition");if(!ctx)return;
    const items=ctx.data.locations||[];if(items.length===1){const item=items[0];await openFile(item.path,{line:item.line,column:item.column});}
    else showLspResults(items.map(i=>({label:i.path+":"+i.line,path:i.path,pos:{line:i.line,column:i.column}})));
  }catch(e){notify("LSP: "+e.message,"error");}
}
async function lspReferences(){
  try{const ctx=await lspContext("references");if(!ctx)return;
    showLspResults((ctx.data.locations||[]).map(i=>({label:i.path+":"+i.line,path:i.path,pos:{line:i.line,column:i.column}})));
  }catch(e){notify("References: "+e.message,"error");}
}
async function verifyLspSource(ctx){
  if(typeof ctx.data.source_sha256!=="string"||!globalThis.crypto?.subtle)return false;
  const hash=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(ctx.text));
  return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,"0")).join("")===ctx.data.source_sha256
    && activeTab()===ctx.tab && state.ed.text()===ctx.text;
}
async function lspCompletion(){
  try{const ctx=await lspContext("completion");if(!ctx)return;
    if(!await verifyLspSource(ctx))return notify("Completion source hash changed","warn");
    showLspResults((ctx.data.items||[]).filter(i=>typeof i.label==="string").map(i=>({label:i.label+(i.safe_edit?"":" (preview only)"),
      action:()=>{if(activeTab()!==ctx.tab||state.ed.text()!==ctx.text)return notify("Completion buffer changed","warn");
        const e=i.safe_edit;
        if(!e||!Number.isInteger(e.start)||!Number.isInteger(e.end)||e.start<0||e.start>e.end||e.end>ctx.text.length||
           typeof e.text!=="string"||!/^[A-Za-z_$-][A-Za-z0-9_$:.-]{0,127}$/.test(e.text))
          return notify(i.hold||"Completion snippet or unsupported edit; preview only","warn");
        const updated=ctx.text.slice(0,e.start)+e.text+ctx.text.slice(e.end);
        state.ed.replaceText(updated);const before=updated.slice(0,e.start+e.text.length).split("\n");
        state.ed.goTo(before.length,before[before.length-1].length+1);
      }})));
  }catch(e){notify("Completion: "+e.message,"error");}
}
async function lspFormatPreview(){
  try{const ctx=await lspContext("format_preview");if(!ctx)return;
    if(!await verifyLspSource(ctx))return notify("Formatting source hash changed","warn");
    const result=ctx.data;
    if(!result.preview_only||result.path!==ctx.tab.path||typeof result.text!=="string"||
       typeof result.source_sha256!=="string"||!/^[a-f0-9]{64}$/.test(result.source_sha256))
      return notify("Invalid formatting preview","error");
    if(result.text===ctx.text)return notify("No formatting change");
    if($("git-panel").hidden)togglePanel("git-toggle");
    $("git-diff").textContent="Language formatting preview (no write)\n"+result.path+"\nSource SHA-256: "+result.source_sha256+
      "\n\n--- current buffer ---\n"+ctx.text+"\n\n+++ proposed buffer +++\n"+result.text;
    notify("Formatting preview ready. Choose Apply to change only this buffer.");
    showLspResults([{label:"Apply formatting to current buffer (not saved)",action:()=>{
      if(activeTab()!==ctx.tab||state.ed.text()!==ctx.text)return notify("Stale formatting preview discarded","warn");
      state.ed.replaceText(result.text);notify("Formatting applied to buffer, not saved");
    }}]);
  }catch(e){notify("Formatting: "+e.message,"error");}
}
async function lspRenamePreview(name){
  try{const ctx=await lspContext("rename_preview",{new_name:name});if(!ctx)return;
    const edits=ctx.data.edits||[];notify("Rename preview: "+edits.length+" file(s). No writes.");
    showLspResults(edits.map(i=>({label:i.path+" (preview only)",action:()=>{
      if($("git-panel").hidden)togglePanel("git-toggle");
      $("git-diff").textContent="LSP rename preview (no write)\n"+i.path+"\nExpected SHA-256: "+i.expected_sha256+"\n\n"+i.text;
    }})));
  }catch(e){notify("Rename preview: "+e.message,"error");}
}
async function lspDiagnose(){
  try{const ctx=await lspContext("diagnostics");if(!ctx)return;
    const items=ctx.data.diagnostics||[];notify("Language server diagnostics: "+items.length);
    showLspResults(items.map(i=>({label:i.severity+": "+i.message,path:i.path,pos:{line:i.line,column:i.column}})));
  }catch(e){notify("Diagnostics: "+e.message,"error");}
}
/* ---------- palette ---------- */
const COMMANDS = [
  ["Save file", () => saveActive()],
  ["Format document", () => formatDocument()],
  ["Go to definition", () => goDefinition()],
  ["Language server: cross-file definition", () => lspDefinition()],
  ["Language server: find references", () => lspReferences()],
  ["Language server: completion", () => lspCompletion()],
  ["Language server: diagnostics", () => lspDiagnose()],
  ["Language server: format preview", () => lspFormatPreview()],
  ["Language server: rename preview", () => openPalette("lsp-rename")],
  ["Language server: refresh snapshot", async()=>{ const r=await api("/api/lsp",{method:"POST",body:{action:"refresh"}});notify(r.status==="OK"?"LSP snapshot reset":r.reason||"LSP unavailable");}],
  ["Search symbols (saved file)", () => openPalette("symbols")],
  ["Close tab", () => { if (state.active) closeTab(state.active); }],
  ["Toggle find and replace", () => toggleFind()],
  ["Undo", () => state.ed.undo()], ["Redo", () => state.ed.redo()],
  ["Toggle explorer", () => togglePanel("explorer-toggle")],
  ["Toggle source control", () => togglePanel("git-toggle")],
  ["Toggle terminal", () => togglePanel("terminal-toggle")],
  ["Toggle innovations", () => togglePanel("innovations-toggle")],
  ["Open Python debugger", () => openDebugger()],
  ["Git: refresh status and diff", () => gitRefresh()],
  ["Refresh explorer", () => loadDir("", $("file-tree"))],
];

function openPalette(mode) {
  const p = $("palette"); if (!p.hidden) { setPaletteMode(mode); return; }
  state.palette.opener = document.activeElement;
  p.hidden = false; setPaletteMode(mode);
}
function setPaletteMode(mode) {
  const input = $("palette-query");
  state.palette.mode = mode; input.value = mode === "commands" ? ">" : mode==="symbols"?"@":"";
  input.focus(); updatePalette();
}
function closePalette() {
  const p = $("palette"); if (p.hidden) return;
  p.hidden = true; clearTimeout(state.palette.timer);
  const o = state.palette.opener; state.palette.opener = null;
  if (o && document.contains(o) && typeof o.focus === "function") o.focus(); else state.ed && state.ed.focus();
}
function updatePalette() {
  const raw = $("palette-query").value; const seq = ++state.palette.seq;
  clearTimeout(state.palette.timer);
  if(state.palette.mode==="lsp-rename"){const name=raw.trim();renderPalette(name?[{label:"Preview rename to "+name,action:()=>lspRenamePreview(name)}]:[]);return;}
  if(state.palette.mode==="lsp-results"){renderPalette((state.palette.lspItems||[]).filter(x=>x.label.toLowerCase().includes(raw.toLowerCase())));return;}
  if (raw.startsWith(">")) {
    const term = raw.slice(1).trim().toLowerCase();
    renderPalette(COMMANDS.filter(([n]) => n.toLowerCase().includes(term)).map(([n], i) => ({ label: n, command: COMMANDS.findIndex((c) => c[0] === n) })));
    return;
  }
  if(raw.startsWith("@")) { const t=activeTab(); if(!t){renderPalette([]);return;} state.palette.timer=setTimeout(async()=>{try{const d=await api(`/api/language?path=${q(t.path)}`); if(seq!==state.palette.seq||$("palette").hidden)return; const term=raw.slice(1).toLowerCase(); renderPalette((d.symbols||[]).filter(x=>x.name.toLowerCase().includes(term)).map(x=>({label:`${x.name} (${x.kind}) · line ${x.line}`,path:t.path,pos:{line:x.line,column:x.column}}))); if(t.dirty)notify("Symbols reflect saved file, not unsaved buffer","warn");}catch(e){notify(e.message,"error");}},150);return;}
  const local = [...state.tabs.keys()].filter((p) => p.toLowerCase().includes(raw.trim().toLowerCase())).map((p) => ({ label: p, path: p }));
  if (!raw.trim()) { renderPalette(local); return; }
  renderPalette(local);
  state.palette.timer = setTimeout(async () => {
    try {
      const d = await api(`/api/search?q=${q(raw.trim())}`);
      if (seq !== state.palette.seq) return;
      const seen = new Set(local.map((x) => x.path));
      const more = (d.results || []).filter((r) => !seen.has(r.path)).map((r) => ({ label: r.path, path: r.path }));
      renderPalette([...local, ...more]);
      if (d.indexing || d.indexed === false) { notify("Search indexing in background…","warn"); state.palette.timer=setTimeout(()=>{if(seq===state.palette.seq&&!$("palette").hidden)updatePalette();},250); }
    } catch (e) { if (seq === state.palette.seq) notify(`Search failed: ${e.message}`, "error"); }
  }, 150);
}
function renderPalette(items) {
  state.palette.items = items.slice(0, 50); state.palette.index = 0;
  const ul = $("palette-results"); const frag = document.createDocumentFragment();
  state.palette.items.forEach((it, i) => {
    const li = document.createElement("li"); li.setAttribute("role", "presentation");
    const b = document.createElement("button"); b.type = "button"; b.className = "node-row"; b.id = `palette-item-${i}`;
    b.setAttribute("role", "option");
    if (it.path) b.dataset.path = it.path; else b.dataset.command = String(it.command);
    b.dataset.index = String(i); b.textContent = it.label; b.tabIndex = -1;
    li.append(b); frag.append(li);
  });
  if (!items.length) { const li = document.createElement("li"); li.className = "muted"; li.textContent = "No results"; frag.append(li); }
  ul.replaceChildren(frag); highlightPalette();
}
function highlightPalette() {
  const btns = $("palette-results").querySelectorAll("button[role=option]");
  btns.forEach((b, i) => { const on = i === state.palette.index; b.setAttribute("aria-selected", String(on)); b.parentElement.classList.toggle("active", on); });
  const sel = btns[state.palette.index];
  if (sel) { $("palette-query").setAttribute("aria-activedescendant", sel.id); sel.scrollIntoView({ block: "nearest" }); }
  else $("palette-query").removeAttribute("aria-activedescendant");
}
function choosePalette(index) {
  const it = state.palette.items[index]; if (!it) return;
  closePalette();
  if (typeof it.action==="function")it.action(); else if (it.path) openFile(it.path,it.pos); else COMMANDS[it.command][1]();
}

/* ---------- panels / layout ---------- */
function togglePanel(btnId) {
  const btn = $(btnId); const panel = $(btn.getAttribute("aria-controls"));
  if (btnId === "innovations-toggle" && panel.hidden && !state.innovations) { notify("Innovations module unavailable", "warn"); return; }
  if(btnId==="innovations-toggle"){
    const dbg=$("debugger-panel"),ext=$("extensions-panel"),inno=$("innovations-panel").querySelector(".nol-innovations:not(#debugger-panel)");if(ext)ext.hidden=false;
    if(dbg&&!dbg.hidden&&!panel.hidden){dbg.hidden=true;if(inno)inno.hidden=false;$("debugger-open").setAttribute("aria-expanded","false");btn.setAttribute("aria-expanded","true");return;}
    if(dbg)dbg.hidden=true;if(inno)inno.hidden=false;$("debugger-open").setAttribute("aria-expanded","false");
  }
  const show = panel.hidden; panel.hidden = !show; btn.setAttribute("aria-expanded", String(show));
  if (btnId === "terminal-toggle" && show) $("terminal-command").focus();
  const sidebar=document.querySelector(".sidebar");
  if (sidebar) { sidebar.hidden=$("explorer-panel").hidden && $("git-panel").hidden; $("workspace").classList.toggle("no-sidebar", sidebar.hidden); }
}
function setSize(prefix, value) {
  const ws = $("workspace");
  ["small", "medium", "large"].forEach((s) => ws.classList.remove(`${prefix}-${s}`));
  ws.classList.add(`${prefix}-${["small", "medium", "large"].includes(value) ? value : "medium"}`);
}
function toggleFind(force) {
  const panel = $("find-panel"); const show = force ?? panel.hidden;
  if (show && !activeTab()) { notify("Open a file to search", "warn"); return; }
  panel.hidden = !show; $("find-toggle").setAttribute("aria-expanded", String(show));
  if (show) { $("find-query").focus(); $("find-query").select(); syncQuery(); } else state.ed.focus();
}
function syncQuery() { state.ed.setQuery($("find-query").value, $("replace-query").value); }

function showWorkspace() {
  if (state.startedWorkspace) return;
  state.startedWorkspace = true;
  $("welcome-screen").hidden = true; $("workspace").hidden = false;
  $("workspace-name").textContent = state.workspace.split(/[\\/]/).filter(Boolean).pop() || "Workspace";
  loadDir("", $("file-tree")); gitRefresh(); mountInnovations(); terminalCapabilities(); mountProjectTools();
  refreshToolbar(); renderDiagnostics();
}
async function startWorkspace(openInnovations) {
  try { await ensureSession(); } catch (e) { notify(`Cannot start: ${e.message}`, "error"); return; }
  showWorkspace();
  if (openInnovations) {state.openInnovationsRequested=true; if(state.innovations&&$("innovations-panel").hidden) togglePanel("innovations-toggle");}
  $("explorer-toggle").focus();
}

async function mountProjectTools() {
  const host=$("project-tools-host"); if(!host || host.dataset.mounted) return;
  host.dataset.mounted="true";
  try {const mod=await import("./project_tools.js");mod.installProjectTools({host,api,onJump:(path,line,column,connection)=>openFile(path,{line,column,connection}),notify});}
  catch(_e){host.textContent="Project tools unavailable";}
}

async function openDebugger() {
  await mountInnovations();
  const panel=$("debugger-panel");
  if(!panel){notify("Debugger unavailable","warn");return;}
  const host=$("innovations-panel"),ext=$("extensions-panel"),inno=host.querySelector(".nol-innovations:not(#debugger-panel)");
  if(!host.hidden&&!panel.hidden){host.hidden=true;panel.hidden=true;if(inno)inno.hidden=false;if(ext)ext.hidden=false;$("debugger-open").setAttribute("aria-expanded","false");return;}
  host.hidden=false;panel.hidden=false;if(inno)inno.hidden=true;if(ext)ext.hidden=true;
  $("innovations-toggle").setAttribute("aria-expanded","false");$("debugger-open").setAttribute("aria-expanded","true");
  host.scrollTop=0;panel.querySelector("input")?.focus();
}

async function mountInnovations() {
  if (state.innovationsMounted) return; state.innovationsMounted = true;
  try {
    const mod = await import("./innovations.js");
    if (typeof mod.mountInnovations !== "function") throw new Error("no mountInnovations");
    state.innovations = mod;
    await mod.mountInnovations($("innovations-panel"), api);
    try {
      const dbg=await import("./debugger.js");const el=document.createElement("div");el.id="debugger-panel";el.className="nol-innovations";el.hidden=true;$("innovations-panel").append(el);dbg.mountDebugger(el,api);$("debugger-open").disabled=false;
    } catch(_err) { $("debugger-open").disabled=true; }
    try {
      const extension = await import("./extensions.js");
      const panel = document.createElement("section");
      panel.id = "extensions-panel"; panel.setAttribute("aria-label","Extensions");
      $("innovations-panel").append(panel);
      await extension.mountExtensions(panel, (action,payload) => api("/api/extensions/"+action,{method:"POST",body:JSON.stringify(payload)}));
      $("extensions-toggle").disabled=false;
    } catch (_e) { notify("Extension Center unavailable", "warn"); }
    try { const fabric=await import("./node_fabric.js"); await fabric.mountNodeFabric($("innovations-panel"),api); }
    catch (_e) { notify("Node fabric unavailable","warn"); }
    if(state.openInnovationsRequested&&$("innovations-panel").hidden)togglePanel("innovations-toggle");
  } catch (_e) {
    state.innovations = null; $("innovations-toggle").disabled = true;
    $("innovations-toggle").title = "innovations.js unavailable";
  }
}

/* ---------- git ---------- */
function gitPaths(fallbackToActive = true) {
  const raw = $("git-paths").value.split("\n").map((s) => s.trim()).filter(Boolean);
  const list = raw.length ? raw : (fallbackToActive && state.active ? [state.active] : []);
  const bad = list.find((p) => p.startsWith("-") || p.startsWith("/") || /^[A-Za-z]:/.test(p) || p.split(/[\\/]/).includes(".."));
  if (bad) { notify(`Rejected git path: ${bad}`, "error"); return null; }
  return list;
}
async function git(action, extra = {}) {
  try {
    const d = await api("/api/git", { method: "POST", body: JSON.stringify({ action, ...extra }) });
    if (d.exit_code) notify(`git ${action} exited ${d.exit_code}`, "warn");
    return d;
  } catch (e) { notify(`git ${action} failed: ${e.message}`, "error"); return null; }
}
async function gitRefresh() {
  const paths = gitPaths(false) || [];
  const [s, d, staged, branches] = await Promise.all([git("status"), git("diff", { paths }),git("staged_diff",{paths}),git("branch")]);
  if (s) $("git-status").textContent = s.output || "(clean)";
  if (d && staged) $("git-diff").textContent = (d.output||"(no unstaged diff)")+"\n--- Staged ---\n"+(staged.output||"(no staged diff)");
  if (branches) $("git-branches").textContent=branches.output||"(no branches)";
}
async function gitMutate(action, extra) {
  const r = await git(action, extra);
  if (r) { notify(`git ${action}: ${(r.output || "done").split("\n")[0] || "done"}`, r.exit_code ? "warn" : "info"); await gitRefresh(); }
  return !!r && r.exit_code===0;
}

/* ---------- terminal ---------- */
function termAppend(text) {
  const out = $("terminal-output");
  const stick = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
  state.term.text += text;
  if (state.term.text.length > TERM_MAX_CHARS) state.term.text = "[earlier output truncated]\n" + state.term.text.slice(-TERM_MAX_CHARS);
  out.textContent = state.term.text;
  if (stick) out.scrollTop = out.scrollHeight;
}
async function terminalCapabilities() {
  try { const d=await api("/api/terminal/capabilities"); const select=$("terminal-shell"); select.replaceChildren(); for(const shell of d.shells||[]) { const opt=document.createElement("option"); opt.value=shell; opt.textContent=shell; select.append(opt); } select.value=d.default||select.value; $("terminal-run").disabled=!d.enabled; if(!d.enabled) termAppend("[Terminal disabled: launch with --allow-shell to enable]\n"); } catch(e) { notify(`Terminal capabilities: ${e.message}`,"warn"); }
}
async function runTerminal() {
  const input = $("terminal-command"); const command = input.value.trim();
  if (!command || state.term.running) return;
  state.term.running = true; $("terminal-run").disabled = true;
  termAppend(`$ ${command}\n`);
  try {
    const { id } = await api("/api/terminal/start", { method: "POST", body: JSON.stringify({ command, shell:$("terminal-shell").value || undefined }) });
    state.term.id = id; $("terminal-cancel").disabled=false; input.value = "";
    await pollTerminal(id);
  } catch (e) { termAppend(`[error] ${e.message}\n`); notify(`Terminal: ${e.message}`, "error"); }
  finally { state.term.running = false; state.term.id = ""; $("terminal-cancel").disabled=true; $("terminal-run").disabled = false; }
}
async function pollTerminal(id) {
  let cursor = 0; let delay = 200; let errors = 0; const t0 = Date.now();
  while (Date.now() - t0 < TERM_MAX_MS) {
    try {
      const d = await api(`/api/terminal/poll?id=${q(id)}&cursor=${q(cursor)}`);
      errors = 0;
      if (d.output) { termAppend(d.output); delay = 200; } else delay = Math.min(delay * 1.5, 1000);
      if (typeof d.cursor === "number") cursor = d.cursor;
      if (Array.isArray(d.diagnostics) && d.diagnostics.length) { state.diags.terminal = d.diagnostics.slice(0, 200); renderDiagnostics(); }
      if (d.done) {
        termAppend(`[exit ${d.exit_code}]\n`); notify(`Command finished (exit ${d.exit_code})`, d.exit_code ? "warn" : "info");
        gitRefresh(); return;
      }
    } catch (e) {
      if (++errors >= TERM_MAX_ERRORS) { termAppend(`[polling stopped: ${e.message}]\n`); return; }
    }
    await new Promise((r) => setTimeout(r, delay));
  }
  termAppend("[polling stopped: time limit reached]\n");
}

/* ---------- session recovery adapter (logic lives in session_restore.js) ---------- */
function sessionSnapshot() {
  const tabs = [];
  for (const tab of state.tabs.values()) {
    const view = state.ed.snapshot(tab); const text = tabText(tab);
    const item = { path: tab.path, original_sha256: tab.sha, selection: view.selection, scrollTop: view.scrollTop, scrollLeft: view.scrollLeft };
    if (text !== tab.saved) item.draft_text = text;
    tabs.push(item);
  }
  const ws = $("workspace");
  const size = (p) => ["small", "medium", "large"].find((s) => ws.classList.contains(`${p}-${s}`)) || "medium";
  return {
    schema: "nol.ide-session.v1", tabs, active: state.active,
    layout: {
      sidebar: size("side"), terminal: size("term"),
      explorer: !$("explorer-panel").hidden, git: !$("git-panel").hidden, terminalOpen: !$("terminal-panel").hidden,
      innovations: !$("innovations-panel").hidden,
      theme: document.documentElement.dataset.theme === "light" ? "light" : "dark", autosave: autosaveOn(),
    },
  };
}
function addRestoredTab(r) {
  const tab = { path: r.path, text: r.text, saved: r.saved, sha: r.sha, dirty: r.text !== r.saved, conflict: r.conflict, recovered: r.recovered, saving: false, language: state.ed.langName(r.path) };
  state.ed.prepare(tab, r.selection, { top: r.scrollTop, left: r.scrollLeft });
  state.tabs.set(tab.path, tab);
}
function applySessionLayout(l) {
  $("sidebar-size").value = l.sidebar; setSize("side", l.sidebar);
  $("terminal-size").value = l.terminal; setSize("term", l.terminal);
  for (const [want, btn, panel] of [[l.explorer, "explorer-toggle", "explorer-panel"], [l.git, "git-toggle", "git-panel"], [l.terminalOpen, "terminal-toggle", "terminal-panel"]]) {
    if ($(panel).hidden === want) togglePanel(btn);
  }
  const inn = $("innovations-panel");
  if (l.innovations) { if (inn.hidden) { if (state.innovations) togglePanel("innovations-toggle"); else state.openInnovationsRequested = true; } }
  else { state.openInnovationsRequested = false; if (!inn.hidden) togglePanel("innovations-toggle"); }
  const light = l.theme === "light"; const tg = $("theme-toggle");
  if (tg.checked !== light) { tg.checked = light; tg.dispatchEvent(new Event("change", { bubbles: true })); }
}
function setupRecovery() {
  recovery = createSessionRecovery(api, {
    collect: sessionSnapshot,
    started: () => state.startedWorkspace,
    showWorkspace, notify,
    confirm: (m) => window.confirm(m),
    readFile: (path) => api(`/api/file?path=${q(path)}`),
    hasTab: (p) => state.tabs.has(p),
    addTab: addRestoredTab,
    activate: (p) => {
      if (p) { activate(p); for (const path of state.tabs.keys()) loadDiagnostics(path); }
      else { renderTabs(); markTree(); refreshToolbar(); }
    },
    applyLayout: applySessionLayout,
    // Recovery keeps autosave off so restored drafts are never saved without an explicit Save.
    disableAutosave() {
      const t = $("autosave-toggle"); t.checked = false; t.dispatchEvent(new Event("change")); t.disabled = true;
    },
    done(restored) {
      $("autosave-toggle").disabled = false;
      if (!restored) return;
      if (state.active) state.ed.focus(); else $("explorer-toggle").focus();
    },
  });
  recovery.refresh();
}

/* ---------- wiring ---------- */
function wire() {
  $("open-workspace").addEventListener("click", () => startWorkspace(false));
  $("open-workflow").addEventListener("click", () => startWorkspace(true));

  $("debugger-open").addEventListener("click",()=>openDebugger());
  ["explorer-toggle", "git-toggle", "terminal-toggle", "innovations-toggle"].forEach((id) => $(id).addEventListener("click", () => togglePanel(id)));
  $("extensions-toggle").addEventListener("click", () => {
    if ($("innovations-panel").hidden || ($("debugger-panel") && !$("debugger-panel").hidden)) togglePanel("innovations-toggle");
    $("extensions-panel")?.scrollIntoView({block:"start"});
    $("extensions-panel")?.querySelector("button,select,input")?.focus();
  });
  $("sidebar-size").addEventListener("change", (e) => setSize("side", e.target.value));
  $("terminal-size").addEventListener("change", (e) => setSize("term", e.target.value));
  $("open-palette").addEventListener("click", () => openPalette("commands"));

  $("file-tree").addEventListener("click", (e) => {
    const b = e.target.closest(".node-row"); if (!b) return;
    if (b.dataset.type === "directory") toggleDir(b); else openFile(b.dataset.path);
  });
  $("editor-tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-path]"); if (b) { activate(b.dataset.path); state.ed.focus(); } });
  $("editor-tabs").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const tabs = [...$("editor-tabs").querySelectorAll("[role=tab]")]; const i = tabs.indexOf(document.activeElement); if (i < 0) return;
    e.preventDefault(); const n = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    activate(n.dataset.path); $("editor-tabs").querySelector(`[data-path="${CSS.escape(n.dataset.path)}"]`)?.focus();
  });
  $("close-tab").addEventListener("click", () => { if (state.active) closeTab(state.active); });
  $("save-file").addEventListener("click", () => saveActive());
  $("autosave-toggle").addEventListener("change", () => {
    for (const t of state.tabs.values()) {
      if (!autosaveOn()) cancelAutosave(t);
      else if (isDirty(t)) scheduleAutosave(t);
    }
    notify(autosaveOn() ? "Autosave on (600 ms after last edit)" : "Autosave off");
  });
  $("undo").addEventListener("click", () => state.ed.undo());
  $("redo").addEventListener("click", () => state.ed.redo());
  $("find-toggle").addEventListener("click", () => toggleFind());

  const fp = $("find-panel");
  fp.addEventListener("submit", (e) => { e.preventDefault(); syncQuery(); state.ed.next(); });
  fp.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); toggleFind(false); } });
  $("find-query").addEventListener("input", syncQuery); $("replace-query").addEventListener("input", syncQuery);
  $("find-next").addEventListener("click", () => { syncQuery(); state.ed.next(); });
  $("replace-one").addEventListener("click", () => { syncQuery(); state.ed.replaceOne(); });
  $("replace-all").addEventListener("click", () => { syncQuery(); state.ed.replaceAll(); });

  $("exit-editor").addEventListener("click", () => {
    const first = $("diagnostics-list").querySelector("button[data-line]");
    (first || $("diagnostics-panel")).focus();
  });
  $("diagnostics-list").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-line]"); if (!b) return;
    openFile(b.dataset.path, { line: Number(b.dataset.line), column: Number(b.dataset.column) });
  });

  // git
  document.querySelector("#git-panel form").addEventListener("submit", (e) => e.preventDefault());
  $("git-stage").addEventListener("click", () => { const p = gitPaths(); if (!p) return; if (!p.length) return notify("Choose paths to stage", "warn"); gitMutate("stage", { paths: p }); });
  $("git-unstage").addEventListener("click", () => { const p = gitPaths(); if (!p) return; if (!p.length) return notify("Choose paths to unstage", "warn"); gitMutate("unstage", { paths: p }); });
  $("git-commit").addEventListener("click", () => {
    const message = $("git-message").value.trim(); if (!message) return notify("Enter a commit message", "warn");
    const paths=gitPaths(); if (!paths?.length) return notify("Enter exactly the staged paths to commit","warn");
    gitMutate("commit", { message, paths }).then(ok => { if(ok) $("git-message").value = ""; });
  });
  $("git-create").addEventListener("click", () => { const branch=$("git-branch").value.trim(); if(!/^[A-Za-z0-9][A-Za-z0-9_/-]{0,127}$/.test(branch)||branch.includes(".."))return notify("Enter a valid branch name","warn"); gitMutate("branch",{branch}); });
  $("git-switch").addEventListener("click", () => {
    const branch = $("git-branch").value.trim();
    if (!branch || !/^[A-Za-z0-9._/-]+$/.test(branch) || branch.startsWith("-") || branch.includes("..")) return notify("Enter a valid branch name", "warn");
    gitMutate("switch", { branch });
  });

  // terminal: only user-typed command, explicit Run
  document.querySelector(".term-form").addEventListener("submit", (e) => { e.preventDefault(); runTerminal(); });
  $("terminal-run").addEventListener("click", () => runTerminal());
  $("terminal-cancel").addEventListener("click",async()=>{ if(!state.term.id) return; try { await api("/api/terminal/cancel",{method:"POST",body:{id:state.term.id}}); notify("Terminal stop requested"); } catch(e){notify(e.message,"error");} });

  // palette
  const pq = $("palette-query");
  pq.addEventListener("input", updatePalette);
  $("palette").querySelector("form").addEventListener("submit", (e) => { e.preventDefault(); choosePalette(state.palette.index); });
  $("palette-close").addEventListener("click", closePalette);
  $("palette-results").addEventListener("click", (e) => { const b = e.target.closest("button[role=option]"); if (b) choosePalette(Number(b.dataset.index)); });
  $("palette").addEventListener("keydown", (e) => {
    const n = state.palette.items.length;
    if (e.key === "ArrowDown" && n) { e.preventDefault(); state.palette.index = (state.palette.index + 1) % n; highlightPalette(); }
    else if (e.key === "ArrowUp" && n) { e.preventDefault(); state.palette.index = (state.palette.index + n - 1) % n; highlightPalette(); }
    else if (e.key === "Escape") { e.preventDefault(); closePalette(); }
    else if (e.key === "Tab") {
      const f = [pq, ...$("palette-results").querySelectorAll("button"), $("palette-close")].filter((x) => x.tabIndex >= 0 || x === pq);
      const first = f[0]; const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  // global shortcuts (capture so CodeMirror/browser defaults don't double-handle)
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || $("workspace").hidden) return;
    const mod = IS_MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
    if (!mod || e.altKey) return;
    const k = e.key.toLowerCase(); let handled = true;
    if (k === "s" && !e.shiftKey) saveActive();
    else if (k === "p" && e.shiftKey) openPalette("commands");
    else if (k === "p") openPalette("files");
    else if (k === "k" && !e.shiftKey) openPalette("commands");
    else if (k === "j" && !e.shiftKey) togglePanel("terminal-toggle");
    else handled = false;
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  window.addEventListener("beforeunload", (e) => {
    const t = activeTab(); if (t) t.dirty = !state.ed.sameAs(t.saved);
    if ([...state.tabs.values()].some((x) => x.dirty)) { e.preventDefault(); e.returnValue = ""; }
  });
}

async function init() {
  wire();
  await mountEditor();
  $("workspace").dataset.editor = state.ed.kind;
  refreshToolbar();
  $("open-workspace").disabled=false; $("open-workflow").disabled=false;
  setupRecovery();
  window.nolIde = Object.freeze({ api, editorKind: state.ed.kind });
}
init();
