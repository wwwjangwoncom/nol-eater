// NOL IDE opt-in session recovery. Persistence is only the authenticated /api/session-state
// endpoint; this module keeps revisions/timers in memory and never touches web storage.
// Restore imports drafts into editor buffers only: it never writes workspace files.
const SCHEMA = "nol.ide-session.v1";
const MAX_TABS = 32;
const MAX_DRAFT_BYTES = 256 * 1024;
const MAX_TOTAL_BYTES = 1024 * 1024;
const MAX_RANGES = 64;
const MAX_PX = 10000000;
const SAVE_DELAY_MS = 300; // inside the 250-400 ms window
const SIZES = ["small", "medium", "large"];
const SHA = /^[a-f0-9]{64}$/;
const BAD_STATUS = /^(HOLD|FAIL|ERR|REJECT|CONFLICT|BLOCK|DENIED)/i;
// Drafts of credential-like files are never persisted (the clean file is still restorable).
const SENSITIVE = /(^|\/)(\.env(\..*)?|\.netrc|\.npmrc|\.pypirc|id_(rsa|dsa|ecdsa|ed25519)(\..*)?|[^/]*\.(pem|key|p12|pfx|kdbx)|credentials(\.json)?|secrets?\.(json|ya?ml|toml|env))$/i;
const encoder = new TextEncoder();
const byteLength = (s) => encoder.encode(s).length;

function safePath(p) {
  if (typeof p !== "string" || !p || p.length > 1024 || /[\\\u0000-\u001f]/.test(p)) return false;
  if (p.startsWith("/") || p.startsWith("~") || /^[A-Za-z]:/.test(p)) return false;
  return !p.split("/").some((s) => s === "" || s === "." || s === "..");
}
const px = (v) => (Number.isFinite(v) ? Math.min(MAX_PX, Math.max(0, Math.round(v))) : 0);
function cleanRanges(list) {
  const out = (Array.isArray(list) ? list : []).slice(0, MAX_RANGES)
    .filter((r) => r && typeof r === "object")
    .map((r) => ({ anchor: px(r.anchor), head: px(r.head) }));
  return out.length ? out : [{ anchor: 0, head: 0 }];
}
function cleanLayout(l) {
  l = l && typeof l === "object" ? l : {};
  const bool = (v, d) => (typeof v === "boolean" ? v : d);
  return {
    sidebar: SIZES.includes(l.sidebar) ? l.sidebar : "medium",
    terminal: SIZES.includes(l.terminal) ? l.terminal : "medium",
    explorer: bool(l.explorer, true), git: bool(l.git, true), terminalOpen: bool(l.terminalOpen, true),
    innovations: bool(l.innovations, false), theme: l.theme === "light" ? "light" : "dark", autosave: bool(l.autosave, false),
  };
}

/** Validate/bound a raw state. Returns {state, skipped} or null when unusable. */
export function cleanState(raw) {
  if (!raw || typeof raw !== "object" || raw.schema !== SCHEMA || !Array.isArray(raw.tabs)) return null;
  let skipped = 0; const seen = new Set(); const tabs = [];
  for (const t of raw.tabs) {
    if (tabs.length >= MAX_TABS || !t || !safePath(t.path) || seen.has(t.path) || !SHA.test(t.original_sha256)) { skipped++; continue; }
    seen.add(t.path);
    const tab = { path: t.path, original_sha256: t.original_sha256, selection: cleanRanges(t.selection), scrollTop: px(t.scrollTop), scrollLeft: px(t.scrollLeft) };
    if (t.draft_text !== undefined) {
      if (typeof t.draft_text === "string" && !SENSITIVE.test(t.path) && byteLength(t.draft_text) <= MAX_DRAFT_BYTES) tab.draft_text = t.draft_text;
      else skipped++;
    }
    tabs.push(tab);
  }
  const state = { schema: SCHEMA, tabs, active: typeof raw.active === "string" && seen.has(raw.active) ? raw.active : "", layout: cleanLayout(raw.layout) };
  let total = byteLength(JSON.stringify(state));
  while (total > MAX_TOTAL_BYTES) {
    let big = null;
    for (const t of tabs) if (t.draft_text !== undefined && (!big || t.draft_text.length > big.draft_text.length)) big = t;
    if (!big) return null;
    total -= byteLength(JSON.stringify(big.draft_text)) + 14; delete big.draft_text; skipped++;
  }
  return { state, skipped };
}

const count = (x) => (Array.isArray(x) ? x.length : Number.isFinite(x) ? x : 0);
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const same = (a, b) => String(a) === String(b);
const accepted = (d) => !!d && d.revision !== undefined && d.revision !== null && !BAD_STATUS.test(String(d.status || ""));
const isCas = (e) => !!e && (e.status === 409 || e.status === 412 || (e.data && BAD_STATUS.test(String(e.data.status || ""))));

/**
 * hooks: collect(), started(), showWorkspace(), notify(msg,kind), confirm(msg), readFile(path),
 * hasTab(path), addTab(info), activate(path), applyLayout(layout), disableAutosave(), done(restoredCount)
 */
export function createSessionRecovery(api, hooks) {
  const toggle = document.getElementById("session-toggle");
  const all = (sel) => document.querySelectorAll(sel);
  let gen = 0;            // bumped by enable/disable/clear/restore: queued older work is dropped
  let timer = 0;
  let chain = Promise.resolve(); // all requests are serialized so stale responses cannot reorder
  let ack = null; let hasAck = false; // last revision this page restored/cleared/saved
  let held = "";          // non-empty: writes on hold until user restores/clears/re-enables
  let busy = false; let restoring = false;
  let lastSent = "";
  let probe = null;       // last GET summary (display only, never adopted as a write base)

  const enqueue = (task) => { const p = chain.then(task); chain = p.catch(() => {}); return p; };
  const cancelTimer = () => { if (timer) { clearTimeout(timer); timer = 0; } };
  function show(text, kind = "info", toast = false) {
    all("[data-session-summary]").forEach((el) => { el.textContent = text; el.dataset.kind = kind; });
    if (toast) hooks.notify(text, kind);
  }
  function syncButtons() {
    all('[data-session-action="restore"]').forEach((b) => { b.disabled = busy || !probe || !probe.restorable; });
    all('[data-session-action="clear"]').forEach((b) => { b.disabled = busy || !probe || !probe.hasState; });
    toggle.disabled = busy;
  }

  async function getState() {
    const d = await api("/api/session-state");
    if (!d || BAD_STATUS.test(String(d.status || ""))) throw new Error((d && (d.reason || d.error)) || "saved session unavailable");
    probe = { ...describe(d), revision: d.revision };
    syncButtons();
    return d;
  }
  function describe(d) {
    if (d.status==="corrupt") return {text:"Saved session is corrupt. No drafts can be restored; you may clear the recorded revision.",hasState:true,restorable:false};
    if (!d.state) return { text: "No saved session on this device.", hasState: false, restorable: false };
    const parsed = cleanState(d.state);
    if (!parsed) return { text: "A saved session exists but is unreadable or unsafe. It cannot be restored; you can clear it.", hasState: true, restorable: false };
    const tabs = parsed.state.tabs; const drafts = tabs.filter((t) => t.draft_text !== undefined).length;
    const conflicts = count(d.conflicts); const skipped = parsed.skipped + count(d.skipped);
    let text = `Saved session: ${plural(tabs.length, "tab")}, ${plural(drafts, "unsaved draft")}, ${plural(conflicts, "conflict")}${skipped ? `, ${skipped} excluded` : ""}. `;
    text += drafts ? "Restore loads drafts into editor buffers only; nothing is written to files until you press Save." : "Restore opens these files; nothing is written.";
    if (conflicts) text += " Files changed on disk keep your draft and need manual Save review.";
    return { text, hasState: true, restorable: true };
  }
  const refresh = () => enqueue(async () => {
    try { await getState(); show([held, probe.text].filter(Boolean).join(" "), held ? "warn" : "info"); }
    catch (e) { probe = null; syncButtons(); show(`Saved session unavailable: ${e.message}`, "warn"); }
  });

  /* ---- persistence (event-driven, single debounce) ---- */
  function touch() {
    if (timer || !toggle.checked || held || restoring || busy || !hooks.started()) return;
    const g = gen;
    timer = setTimeout(() => { timer = 0; enqueue(() => persist(g)); }, SAVE_DELAY_MS);
  }
  function holdWrites(e) {
    cancelTimer();
    if (isCas(e)) {
      held = "Another window or restart changed the saved session. Recovery writes are on hold: choose Restore previous session or Clear saved session.";
      show(held, "error", true); refresh();
    } else {
      held = `Session recovery paused: ${e.message}. Turn Session recovery off and on to try again.`;
      show(held, "error", true);
    }
  }
  async function persist(g) {
    if (g !== gen || !toggle.checked || held || restoring) return;
    let parsed;
    try { parsed = cleanState(hooks.collect()); } catch (_e) { parsed = null; }
    if (!parsed) return;
    const body = JSON.stringify(parsed.state);
    if (body === lastSent) return;
    try {
      const d = await api("/api/session-state", { method: "POST", body: { action: "save", expected_revision: ack, state: parsed.state } });
      if (!accepted(d)) throw Object.assign(new Error((d && (d.reason || d.error)) || "server did not accept the session"), { data: d });
      ack = d.revision; hasAck = true; lastSent = body; // keep the revision even if superseded
      probe={...describe({state:parsed.state,skipped:d.skipped,conflicts:d.conflicts}),revision:d.revision};
      syncButtons();
      if (g !== gen) return;
      const skipped = parsed.skipped + count(d.skipped);
      show(skipped ? `Session saved; ${plural(skipped, "item")} excluded (too large or unsafe).` : "Session recovery on: saved.", skipped ? "warn" : "info", skipped > 0);
    } catch (e) { if (g === gen) holdWrites(e); }
  }

  /* ---- user actions ---- */
  function enable() {
    const g = ++gen; cancelTimer(); held = ""; lastSent = "";
    show("Checking saved session...");
    return enqueue(async () => {
      if (g !== gen) return;
      try {
        const d = await getState();
        if (g !== gen) return;
        if (probe.hasState && !(hasAck && same(d.revision, ack))) {
          held = "Recovery is on hold: a saved session already exists. Choose Restore previous session or Clear saved session first.";
          show(`${held} ${probe.text}`, "warn", true); return;
        }
        ack = d.revision; hasAck = true;
        show("Session recovery on. Tabs, drafts, selections and layout are saved locally.", "info", true);
        touch();
      } catch (e) {
        toggle.checked = false; show(`Session recovery unavailable: ${e.message}`, "error", true);
      }
    });
  }
  function disable() {
    gen++; cancelTimer(); held = "";
    show("Session recovery off. Any saved session stays on this device until you clear it.", "info", true);
  }

  async function restore() {
    if (busy) return;
    const reviewed=probe?.revision;
    busy = true; restoring = true; gen++; cancelTimer(); toggle.checked=false; syncButtons();
    let restored = 0;
    try {
      await enqueue(async () => {
        const d = await getState();
        if (!d.state) { show("No saved session to restore.", "info", true); return; }
        if (reviewed !== undefined && !same(reviewed,d.revision)) {show("Saved session changed. Review the refreshed summary and click Restore again.","warn",true);return;}
        const parsed = cleanState(d.state);
        if (!parsed) { show("Saved session is unreadable or unsafe; nothing restored. You can clear it.", "error", true); return; }
        const { state } = parsed;
        const flagged = new Set((Array.isArray(d.conflicts) ? d.conflicts : []).map((c) => (typeof c === "string" ? c : c && c.path)).filter(Boolean));
        hooks.showWorkspace();
        hooks.disableAutosave();
        const r = { drafts: 0, conflicts: 0, failed: 0, open: 0 };
        for (const t of state.tabs) {
          if (hooks.hasTab(t.path)) { r.open++; continue; }
          let disk;
          try { disk = await hooks.readFile(t.path); } catch (_e) { disk = null; }
          if (!disk || typeof disk.text !== "string" || !SHA.test(disk.sha256)) {
            if(typeof t.draft_text==="string"){
              // A vanished/unreadable original is not recreated. Keep a conflict proposal in memory.
              hooks.addTab({path:t.path,text:t.draft_text,saved:"",sha:t.original_sha256,conflict:true,recovered:true,selection:t.selection,scrollTop:t.scrollTop,scrollLeft:t.scrollLeft});
              r.drafts++;r.conflicts++;restored++;
            } else r.failed++;
            continue;
          }
          let text = disk.text; let sha = disk.sha256; let conflict = false; let recovered = false;
          if (typeof t.draft_text === "string" && t.draft_text !== disk.text) {
            text = t.draft_text; recovered = true; r.drafts++;
            // Keep the ORIGINAL sha so Save's compare-and-swap rejects a stale overwrite.
            if (disk.sha256 !== t.original_sha256 || flagged.has(t.path)) { conflict = true; sha = t.original_sha256; r.conflicts++; }
          }
          hooks.addTab({ path: disk.path || t.path, text, saved: disk.text, sha, conflict, recovered,
            selection: t.selection, scrollTop: t.scrollTop, scrollLeft: t.scrollLeft });
          restored++;
        }
        hooks.applyLayout(state.layout);
        const target = hooks.hasTab(state.active) ? state.active : (state.tabs.map((t) => t.path).reverse().find((p) => hooks.hasTab(p)) || "");
        hooks.activate(target);
        ack = d.revision; hasAck = true; held = ""; lastSent = "";
        const excluded = parsed.skipped + count(d.skipped);
        const bits = [`${plural(restored, "tab")} restored`, `${plural(r.drafts, "unsaved draft")} loaded into buffers only (not saved)`];
        if (r.conflicts) bits.push(`${plural(r.conflicts, "conflict")}: file changed on disk, draft kept, review with Save`);
        if (r.open) bits.push(`${r.open} already open, left unchanged`);
        if (r.failed) bits.push(`${plural(r.failed, "file")} could not be opened`);
        if (excluded) bits.push(`${excluded} excluded (too large, unsafe or invalid)`);
        const bad = !restored && r.failed;
        show(`${bad ? "Restore failed: " : "Restore: "}${bits.join("; ")}. Autosave and recovery writes stay off.`, bad ? "error" : r.conflicts || r.failed || excluded ? "warn" : "info", true);
      });
    } catch (e) { show(`Restore failed: ${e.message}`, "error", true); }
    finally { restoring = false; busy = false; syncButtons(); hooks.done(restored); }
  }

  async function clear() {
    if (busy) return;
    if (!hooks.confirm("Clear the saved session? Stored tab list, layout and unsaved draft text will be deleted from this device. Open editor buffers are not changed.")) return;
    busy = true; gen++; cancelTimer(); toggle.checked = false; syncButtons();
    try {
      await enqueue(async () => {
        const rev = hasAck ? ack : probe ? probe.revision : (await getState()).revision;
        const d = await api("/api/session-state", { method: "POST", body: { action: "clear", expected_revision: rev } });
        if (!d || d.revision===undefined || BAD_STATUS.test(String(d.status||""))) throw Object.assign(new Error((d && (d.reason || d.error)) || "server did not clear the session"), { data: d });
        ack = d.revision; hasAck = true; held = ""; lastSent = "";
        probe = { text: "No saved session on this device.", hasState: false, restorable: false, revision: d.revision };
        show("Saved session cleared. Session recovery is off.", "info", true);
      });
    } catch (e) {
      if (isCas(e)) { held = "The saved session changed elsewhere, so it was not cleared. Choose Restore previous session to review it, then clear again."; show(held, "error", true); await refresh(); }
      else show(`Clear failed: ${e.message}`, "error", true);
    } finally { busy = false; syncButtons(); }
  }

  /* ---- wiring ---- */
  toggle.addEventListener("change", () => (toggle.checked ? enable() : disable()));
  all("[data-session-action]").forEach((b) => b.addEventListener("click", () => (b.dataset.sessionAction === "restore" ? restore() : clear())));
  for (const id of ["explorer-toggle", "git-toggle", "terminal-toggle", "innovations-toggle"]) document.getElementById(id)?.addEventListener("click", touch);
  for (const id of ["sidebar-size", "terminal-size", "theme-toggle", "autosave-toggle"]) document.getElementById(id)?.addEventListener("change", touch);
  window.addEventListener("nol:did-save", touch);
  window.addEventListener("nol:session-touch", touch);
  syncButtons();

  return {
    touch, refresh, restore, clear,
    enabled: () => toggle.checked,
    dispose() {
      gen++; cancelTimer();
      window.removeEventListener("nol:did-save", touch); window.removeEventListener("nol:session-touch", touch);
    },
  };
}
