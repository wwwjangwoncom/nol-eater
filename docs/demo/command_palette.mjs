export function createCommandPalette({ items, onSelect, onAction }) {
  const backdrop = document.createElement('div');
  backdrop.className = 'cmd-backdrop';
  backdrop.hidden = true;
  backdrop.setAttribute('role', 'dialog');
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-label', 'Command Palette');

  backdrop.innerHTML = `
    <div class="cmd-modal">
      <div class="cmd-input-row">
        <span class="cmd-icon" aria-hidden="true">⌘K</span>
        <input id="cmdInput" type="text" placeholder="Search 135 nodes or commands (run, reset, bug, copy json, 100k)…" autocomplete="off" aria-label="Search nodes and commands">
        <button id="cmdClose" type="button" class="cmd-esc" aria-label="Close palette">ESC</button>
      </div>
      <ul id="cmdList" class="cmd-list" role="listbox"></ul>
      <div class="cmd-foot">
        <span><kbd>↑↓</kbd> Navigate</span>
        <span><kbd>Enter</kbd> Execute</span>
        <span><kbd>R</kbd> Reset Zoom</span>
        <span><kbd>Ctrl+K</kbd> Toggle</span>
      </div>
    </div>
  `;
  document.body.append(backdrop);

  const input = backdrop.querySelector('#cmdInput');
  const list = backdrop.querySelector('#cmdList');
  const closeBtn = backdrop.querySelector('#cmdClose');
  let filtered = [];
  let activeIdx = 0;

  const builtInCommands = [
    { kind: 'cmd', id: 'cmd:run', label: 'Run Live Pipeline (Deterministic SHA-256)', hint: 'Live Wire Lab' },
    { kind: 'cmd', id: 'cmd:bug', label: 'Inject Bug Node (trace_localize Debugger)', hint: 'Debug' },
    { kind: 'cmd', id: 'cmd:reset', label: 'Reset Universe Zoom [R]', hint: 'Camera' },
    { kind: 'cmd', id: 'cmd:copy', label: 'Copy Current Receipt JSON', hint: 'Clipboard' },
    { kind: 'cmd', id: 'cmd:compare', label: 'Open Before vs After Simulator', hint: 'Benchmark' },
    { kind: 'cmd', id: 'cmd:lod100k', label: 'Open 100,000-Node Canvas LOD Viewer', hint: '60fps LOD' },
    { kind: 'cmd', id: 'cmd:lang', label: 'Toggle Language (EN / KR)', hint: 'i18n' },
    { kind: 'cmd', id: 'cmd:contrast', label: 'Toggle High-Contrast Accessibility Mode', hint: 'a11y' }
  ];

  function renderList() {
    const q = input.value.trim().toLowerCase();
    const all = [...builtInCommands, ...items];
    filtered = q ? all.filter(x => x.label.toLowerCase().includes(q) || (x.hint || '').toLowerCase().includes(q)) : all.slice(0, 14);
    filtered = filtered.slice(0, 16);
    if (activeIdx >= filtered.length) activeIdx = 0;

    list.replaceChildren();
    filtered.forEach((item, idx) => {
      const li = document.createElement('li');
      li.className = 'cmd-item' + (idx === activeIdx ? ' active' : '');
      li.setAttribute('role', 'option');
      li.setAttribute('aria-selected', String(idx === activeIdx));
      li.innerHTML = `<span class="cmd-label"></span><span class="cmd-hint"></span>`;
      li.querySelector('.cmd-label').textContent = item.label;
      li.querySelector('.cmd-hint').textContent = item.hint || item.kind;
      li.addEventListener('click', () => choose(item));
      list.append(li);
    });
  }

  function choose(item) {
    close();
    if (item.kind === 'cmd') onAction?.(item.id);
    else onSelect?.(item);
  }

  function open() {
    backdrop.hidden = false;
    input.value = '';
    activeIdx = 0;
    renderList();
    input.focus();
  }

  function close() {
    backdrop.hidden = true;
  }

  input.addEventListener('input', () => { activeIdx = 0; renderList(); });
  input.addEventListener('keydown', ev => {
    if (ev.key === 'ArrowDown') { ev.preventDefault(); activeIdx = (activeIdx + 1) % Math.max(1, filtered.length); renderList(); }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); activeIdx = (activeIdx - 1 + filtered.length) % Math.max(1, filtered.length); renderList(); }
    else if (ev.key === 'Enter' && filtered[activeIdx]) { ev.preventDefault(); choose(filtered[activeIdx]); }
    else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
  });

  closeBtn.addEventListener('click', close);
  backdrop.addEventListener('click', ev => { if (ev.target === backdrop) close(); });

  window.addEventListener('keydown', ev => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'k') {
      ev.preventDefault();
      backdrop.hidden ? open() : close();
      return;
    }
    if (!backdrop.hidden) return;
    if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    if (ev.key === 'r' || ev.key === 'R') { ev.preventDefault(); onAction?.('cmd:reset'); }
    else if (ev.key === '/') { ev.preventDefault(); open(); }
  });

  return { open, close, isOpen: () => !backdrop.hidden };
}
