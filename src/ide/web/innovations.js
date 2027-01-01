let uid = 0;
const LF = String.fromCharCode(10);
const BS = String.fromCharCode(92);
const h = (t, p = {}, ...k) => {
  const e = document.createElement(t);
  for (const [a, v] of Object.entries(p)) {
    if (a === 'text') e.textContent = v;
    else if (a === 'class') e.className = v;
    else if (a.startsWith('on')) e.addEventListener(a.slice(2), v);
    else e.setAttribute(a, v);
  }
  e.append(...k);
  return e;
};
const str = v => (typeof v === 'string' ? v : JSON.stringify(v));
const msg = e => String((e && e.message) || e);
const lines = s => s.split(new RegExp('[,' + LF + String.fromCharCode(13) + ']+')).map(x => x.trim()).filter(Boolean);
const norm = p => String(p ?? '').split(BS).join('/').replace(/^[.][/]/, '').toLowerCase();
const post = async (api, path, body) => {
  try {
    const r = await api(path, { method: 'POST', body: JSON.stringify(body) });
    return r && typeof r === 'object' ? r : { status: 'FAIL', message: 'Invalid response' };
  } catch (e) { return { status: 'FAIL', message: msg(e) }; }
};
function panel(title) {
  const id = 'nol-inn-' + (++uid);
  const st = h('p', { class: 'nol-status', role: 'status', 'aria-live': 'polite', tabindex: '-1', text: 'Idle' });
  const out = h('div', { class: 'nol-out' });
  const body = h('div', { class: 'nol-body' });
  const sec = h('section', { class: 'nol-panel', 'aria-labelledby': id }, h('h2', { id, text: title }), body, st, out);
  return { sec, body, st, out, id };
}
const field = (p, text, el) => { if (!el.id) el.id = p.id + '-' + (++uid); return h('div', { class: 'nol-field' }, h('label', { for: el.id, text }), el); };
const btn = (text, onclick) => h('button', { type: 'button', text, onclick });
async function run(p, ctrls, fn, focus = true) {
  ctrls.forEach(c => { c.disabled = true; });
  p.sec.setAttribute('aria-busy', 'true');
  p.st.textContent = 'Running...';
  try { await fn(); } catch (e) { p.st.textContent = 'FAIL: ' + msg(e); }
  ctrls.forEach(c => { c.disabled = false; });
  p.sec.removeAttribute('aria-busy');
  if (focus) p.st.focus();
}
function show(p, r, keys) {
  const s = r.status ?? (r.ok === true ? 'OK' : r.ok === false ? 'FAIL' : 'HOLD (no status returned)');
  const why = r.message ?? r.reason;
  p.st.textContent = str(s) + (why ? ': ' + str(why) : '');
  p.out.replaceChildren();
  const dl = h('dl');
  for (const k of keys) if (r[k] != null) dl.append(h('dt', { text: k }), h('dd', { text: str(r[k]) }));
  p.out.append(dl);
  return r;
}
export function mountInnovations(container, api) {
  const root = h('div', { class: 'nol-innovations', role: 'region', 'aria-label': 'NOL-EATER innovations' });
  let timer = 0;
  const open = (p, line) => { try { Promise.resolve(api.openFile(p, Number.isInteger(line) && line > 0 ? {line, column:1} : undefined)).catch(() => {}); } catch (e) { /* ignore */ } };
  const ai = panel('AI mailbox triage'); ai.sec.id = 'innovation-ai-panel';
  const ok = h('input', { type: 'checkbox', id: 'innovation-ai-consent' });
  const cid = h('input', { type: 'text', autocomplete: 'off', id: 'innovation-capture-id' });
  const AIK = ['model', 'provider', 'runtime_llm_calls', 'usage', 'billing_status', 'quota_status', 'capture_id', 'result_sha256', 'receipt_sha256', 'plan_sha256', 'node_reference', 'reference', 'graph_reference', 'verified_output'];
  const RK = ['equal', 'equality', 'runtime_llm_calls', 'capture_id', 'result_sha256', 'receipt_sha256', 'reference', 'verified_output'];
  const cap = btn('Capture with AI', () => {
    if (!ok.checked) { ai.st.textContent = 'HOLD: consent required before capture.'; ok.focus(); return; }
    run(ai, [cap, reuse, ok, cid], async () => {
      const r = show(ai, await post(api, '/api/innovation/ai-capture', { task_id: 'mail-triage', approved: true, overage_disabled_confirmed: true }), AIK);
      if (typeof r.capture_id === 'string') cid.value = r.capture_id;
    });
  });
  const reuse = btn('Reuse capture (no LLM)', () => {
    const id = cid.value.trim();
    if (!id) { ai.st.textContent = 'HOLD: capture_id required.'; cid.focus(); return; }
    run(ai, [cap, reuse, ok, cid], async () => { show(ai, await post(api, '/api/innovation/ai-reuse', { capture_id: id }), RK); });
  });
  cap.id='innovation-ai-capture'; reuse.id='innovation-ai-reuse';
  ai.body.append(h('label', { class: 'nol-check' }, ok, ' I confirm subscription overage is disabled and approve one subscribed Claude call on the bundled synthetic mailbox fixture. Billing and quota are not machine-verified. No real mailbox content or generated code execution.'), field(ai, 'capture_id', cid), h('div', { class: 'nol-row' }, cap, reuse));
  const dz = panel('Design preview'); dz.sec.id='innovation-design-panel';
  const html = h('input', { type: 'text', value: 'index.html', id:'innovation-design-html' });
  const css = h('textarea', { rows: '2', id:'innovation-design-css' });
  css.value = 'styles.css';
  const auto = h('input', { type: 'checkbox', id:'innovation-design-auto' });
  let busy = false, again = false, seq = 0;
  const render = r => {
    show(dz, r, ['source_sha256','result_sha256','network_calls','runtime_llm_calls','elapsed_ms']);
    if (Array.isArray(r.diagnostics)) {
      const ul = h('ul', { class: 'nol-diags', 'aria-label': 'Diagnostics' });
      for (const d of r.diagnostics) {
        const x = d && typeof d === 'object' ? d : { message: d };
        const loc = x.path ? str(x.path) + (x.line ? ':' + x.line : '') : '';
        const where = !loc ? '' : typeof api?.openFile === 'function' ? h('button', { type: 'button', class: 'nol-link', text: loc, 'aria-label': 'Open ' + loc, onclick: () => open(x.path, x.line) }) : h('span', { text: loc });
        ul.append(h('li', {}, h('code', { text: str(x.code ?? '') }), ' ', where, ' ', str(x.message ?? '')));
      }
      dz.out.append(ul);
    }
    const b = r.preview_png_base64;
    if (typeof b === 'string' && b.length < 4e6 && b.startsWith('iVBORw0KGgo') && /^[A-Za-z0-9+/]+={0,2}$/.test(b) && r.verified !== false) {
      dz.out.append(h('img', { class: 'nol-preview', alt: 'Rendered static preview', src: 'data:image/png;base64,' + b }));
    }
  };
  const go = async manual => {
    if (busy) { again = true; return; }
    busy = true;
    await run(dz, [prev, html, css], async () => {
      do {
        again = false;
        const id = ++seq;
        const r = await post(api, '/api/innovation/design', { path: html.value.trim() || 'index.html', style_paths: lines(css.value) });
        if (again || id !== seq) continue;
        render(r);
      } while (again);
    }, manual);
    busy = false;
  };
  const prev = btn('Preview', () => go(true)); prev.id='innovation-design-preview';
  dz.body.append(field(dz, 'HTML path', html), field(dz, 'CSS paths (comma or line separated)', css), h('label', { class: 'nol-check' }, auto, ' Auto-rerun on save'), h('div', { class: 'nol-row' }, prev), h('p', { class: 'nol-note', text: 'Static, scoped checks only; not a universal WCAG audit.' }));
  const onSave = ev => {
    if (!auto.checked) return;
    const p = norm(ev && ev.detail && ev.detail.path);
    const set = [html.value, ...lines(css.value)].map(norm);
    if (!p || !set.some(x => x && (p === x || p.endsWith('/' + x) || x.endsWith('/' + p)))) return;
    clearTimeout(timer);
    timer = setTimeout(() => go(false), 400);
  };
  window.addEventListener('nol:did-save', onSave);
  const im = panel('Impact analysis'); im.sec.id='innovation-impact-panel';
  const paths = h('textarea', { rows: '4', id:'innovation-impact-paths' });
  paths.value = ['dag/leaf.py', 'dag/consumer.py', 'dag/independent.py'].join(LF);
  const imp = btn('Analyze impact', () => run(im, [imp, paths], async () => {
    show(im, await post(api, '/api/innovation/impact', { paths: lines(paths.value) }), ['executed', 'cache_hits', 'output_sha256','graph_sha256', 'cold_equal','elapsed_ms','runtime_llm_calls']);
  }));
  imp.id='innovation-impact-run';
  im.body.append(field(im, 'Paths (one per line)', paths), h('div', { class: 'nol-row' }, imp));
  root.append(ai.sec, dz.sec, im.sec);
  if (container) container.replaceChildren(root);
  return () => { clearTimeout(timer); window.removeEventListener('nol:did-save', onSave); root.remove(); };
}
