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
const msg = e => String((e && e.message) || e);

export function mountExtensions(container, api) {
  const root = h('div', { class: 'nol-extensions', role: 'region', 'aria-label': 'Extension Center', 'data-testid': 'extension-center' });
  container.replaceChildren(root);
  // api(action, payload) -> ExtensionService.dispatch result; the host page owns transport.
  const call = async (action, payload) => {
    try {
      const r = await api(action, payload);
      return r && typeof r === 'object' ? r : { status: 'REJECT', reason: 'Invalid response' };
    } catch (e) { return { status: 'REJECT', reason: msg(e) }; }
  };
  let busy=false;let destroyed=false;let seq=0;
  const inputDrafts=new Map();
  const card = x => {
    const sid = 'ext-' + x.extension_id.replace(/[^a-z0-9]/g, '-');
    const st = h('p', { class: 'nol-ext-status', role: 'status', 'aria-live': 'polite', tabindex: '-1', 'data-testid': sid + '-status', text: 'State: ' + x.state });
    const out = h('pre', { 'data-testid': sid + '-output' });
    const consent = h('input', { type: 'checkbox', id: sid + '-consent', 'data-testid': sid + '-consent' });
    const input = h('textarea', { id: sid + '-input', rows: '3', 'data-testid': sid + '-input', 'aria-label': 'Input text', maxlength: '16384' });
    input.value = inputDrafts.get(x.extension_id) ?? '{"a":1}';
    input.addEventListener("input",()=>inputDrafts.set(x.extension_id,input.value));
    const perms = x.permissions.join(', ');
    const dl = h('dl', {},
      h('dt', { text: 'Pin' }), h('dd', { text: x.pin, 'data-testid': sid + '-pin' }),
      h('dt', { text: 'Version' }), h('dd', { text: x.version }),
      h('dt', { text: 'Permissions' }), h('dd', { text: perms, 'data-testid': sid + '-permissions' }),
      h('dt', { text: 'Source' }), h('dd', { text: x.source }),
      h('dt', { text: 'Host source SHA-256' }), h('dd', { text: x.host_source_sha256 }),
      h('dt', { text: 'Manifest validator SHA-256' }), h('dd', { text: x.manifest_validator_sha256 }),
      h('dt', { text: 'Tool source descriptor SHA-256' }), h('dd', { text: x.tool_sha256.join(', ') }),
      h('dt', { text: 'Trust' }), h('dd', { text: x.trust }),
      h('dt', { text: 'Attachment scope' }), h('dd', { text: x.attachment_scope }),
      h('dt', { text: 'Impact' }), h('dd', { text: x.impact }),
      h('dt', { text: 'Nodes' }), h('dd', { text: x.node_ids.join(' -> ') }));
    const btns = [];
    const act = (label, action, build, needConsent) => {
      const b = h('button', { type: 'button', text: label, 'data-testid': sid + '-' + action, onclick: async () => {
        if (busy || destroyed) return;
        if (action==="run" && new TextEncoder().encode(input.value).length>16384){st.textContent="HOLD: UTF-8 input limit exceeded.";return;}
        if (needConsent && !consent.checked) { st.textContent = 'HOLD: explicit consent required.'; consent.focus(); return; }
        busy=true; root.querySelectorAll("button").forEach(z=>{z.disabled=true;});
        const r = await call(action, build());
        st.textContent = String(r.status) + (r.reason ? ': ' + r.reason : '') + (r.result ? ' (' + r.result + ')' : '');
        out.textContent = r.output != null ? String(r.output) : (r.status==='OK' && action==='verify' ? 'Verified: '+r.manifest_sha256+' | attached: '+String(r.attached)+' | signed: '+String(r.verified_signature) : '');
        consent.checked=false;
        if (r.status === 'OK' && action !== 'run' && action !== 'verify') await refresh();
        else st.focus();
        busy=false;root.querySelectorAll("button").forEach(z=>{z.disabled=false;});
      } });
      btns.push(b);
      return b;
    };
    const base = () => ({ extension_id: x.extension_id, pin: x.pin });
    const full = () => ({ ...base(), grants: [...x.permissions], approved: consent.checked });
    const row = h('div', { class: 'nol-ext-row' },
      act('Connect', 'connect', full, true),
      act('Verify', 'verify', base, false),
      act('Run', 'run', () => ({ ...full(), input_text: input.value }), true),
      act('Disconnect', 'disconnect', () => ({ ...base(), approved: consent.checked }), true));
    return h('section', { class: 'nol-ext-card', 'aria-labelledby': sid + '-h', 'data-testid': sid },
      h('h2', { id: sid + '-h', text: x.title }), dl,
      h('label', { class: 'nol-ext-check', for: sid + '-consent' }, consent,
        ' I approve exactly these permissions for this pinned bundled extension. No download or arbitrary code.'),
      h('label', { for: sid + '-input', text: 'Input text' }), input, row, st, out);
  };
  async function refresh() {
    const current=++seq;
    const r = await call('list', {});
    if(destroyed||current!==seq)return;
    if (r.status !== 'OK' || !Array.isArray(r.extensions)) {
      root.replaceChildren(h('p', { role: 'status', text: 'HOLD: ' + (r.reason || 'extension list unavailable') }));
      return;
    }
    root.replaceChildren(...r.extensions.map(card));
  }
  refresh();
  return { refresh, destroy: () => {destroyed=true;seq++;root.remove();} };
}
