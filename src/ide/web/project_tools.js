const ROW_LIMIT = 100;
const TEXT_LIMIT = 2000;
const OUTPUT_LIMIT = 24000;

function asText(value) {
  return typeof value === 'string' ? value : JSON.stringify(value) ?? '';
}

function bounded(value, limit = TEXT_LIMIT) {
  const text = asText(value);
  return text.length > limit ? text.slice(0, limit) + '…' : text;
}

function responseRows(response, ...keys) {
  return keys.map(key => response[key]).find(Array.isArray);
}

function blocked(response) {
  return response.ok === false || Boolean(response.error) ||
    /^(hold|reject|fail|error|denied|blocked|rolled_back)/i.test(String(response.status ?? '').trim());
}

export function installProjectTools({ host, api, onJump, notify }) {
  const document = host.ownerDocument;
  const view = document.defaultView;
  function element(tag, text = '', className = '') {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
  }
  function button(text, action) {
    const node = element('button', text, 'btn');
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
  }
  function field(text) {
    const label = element('label', text, 'stack');
    const input = element('input', '', 'field');
    input.type = 'text';
    label.append(input);
    return { label, input };
  }
  function status() {
    const node = element('p', '', 'muted');
    node.setAttribute('role', 'status');
    return node;
  }
  function show(node, message) {
    node.textContent = bounded(message);
  }
  async function post(path, payload, statusNode, fallback, connection) {
    try {
      const response = await api(path, { method: 'POST', body: JSON.stringify(payload), ...(connection?{headers:{'X-NOL-Connection':connection}}:{}) });
      if (!response || typeof response !== 'object' || Array.isArray(response)) {
        throw new Error('Invalid API response');
      }
      describe(statusNode, response, fallback);
      return response;
    } catch (error) {
      describe(statusNode, error.data ?? { error: error.message ?? String(error) }, 'Error');
      return null;
    }
  }
  function describe(node, response, fallback) {
    const detail = response.message ?? response.reason ?? response.error;
    const state = response.status ?? (blocked(response) ? 'Error' : fallback);
    show(node, detail ? bounded(state) + ' — ' + bounded(detail) : state);
  }
  function locationRow(row) {
    if (typeof row?.path !== 'string' || !row.path) return element('span', bounded(row));
    const line = row.line ?? row.line_number ?? 1;
    const column = row.column ?? row.col ?? 1;
    const label = [row.path, line, column].join(':');
    const snippet = row.text ?? row.snippet ?? row.message;
    return button(bounded(snippet ? label + ' ' + asText(snippet) : label), () => {
      onJump(row.path, line, column);
    });
  }
  function renderRows(list, rows, render) {
    list.replaceChildren();
    for (const row of rows.slice(0, ROW_LIMIT)) {
      const item = element('li');
      item.append(render(row));
      list.append(item);
    }
    if (rows.length > ROW_LIMIT) list.append(element('li', 'Additional rows omitted.'));
  }

  const root = element('details', '', 'panel');
  const body = element('div', '', 'stack');
  root.append(element('summary', 'Project Tools', 'panel-title'), body);
  const query = field('Search query');
  const replacement = field('Replacement');
  const projectStatus = status();
  const results = element('ul');
  results.setAttribute('aria-label', 'Search results');
  const previewList = element('ul');
  previewList.setAttribute('aria-label', 'Proposed changes');
  const planLabel = element('p');
  const undoLabel = element('p');
  let revision = 0;
  let plan = null;
  let undoHash = null;
  let projectBusy = false;

  function invalidatePreview() {
    revision += 1;
    plan = null;
    planLabel.textContent = '';
    previewList.replaceChildren();
    apply.disabled = true;
  }
  async function projectAction(action) {
    if (projectBusy) return;
    projectBusy = true;
    for (const control of [search, preview, apply, undo, buildSnapshot, searchSnapshot, refreshSnapshot, clearSnapshot]) control.disabled = true;
    try {
      await action();
    } finally {
      projectBusy = false;
      search.disabled = preview.disabled = false;
      apply.disabled = !plan;
      undo.disabled = !undoHash;
      buildSnapshot.disabled = false;
      searchSnapshot.disabled = refreshSnapshot.disabled = clearSnapshot.disabled = !snapshotId;
    }
  }
  const search = button('Search', () => projectAction(async () => {
    results.replaceChildren();
    const submitted = query.input.value;
    show(projectStatus, 'Searching…');
    const response = await post('/api/project/search', { query: submitted }, projectStatus, 'Search complete');
    if (!response || blocked(response)) return;
    const rows = responseRows(response, 'results', 'matches');
    if (!rows) return show(projectStatus, 'HOLD — Search results missing.');
    if (submitted !== query.input.value) return show(projectStatus, 'Search query changed. Search again.');
    renderRows(results, rows, locationRow);
    if (!rows.length) show(projectStatus, 'No matches.');
    if(response.skipped?.length) show(projectStatus,`Search scope excludes ${response.skipped.length} skipped files; inspect replacement preview for reasons.`);
  }));
  const snapshotStatus = status();
  const snapshotInfo = element('p', '', 'muted');
  const changed = field('Changed files (comma separated)');
  const candidates = element('ul');
  candidates.setAttribute('aria-label', 'Snapshot candidates');
  let snapshotId = null;
  async function snapshotPost(action, payload, success, connection) {
    const response = await post('/api/project-snapshot/' + action, payload, snapshotStatus, success, connection);
    if (response?.status === 'OK') show(snapshotStatus, success);
    return response;
  }
  function showSnapshot(response) {
    snapshotId = response.snapshot_id;
    snapshotInfo.textContent = snapshotId
      ? `Snapshot v${response.version} ${snapshotId.slice(0,12)}, age ${response.age_ms} ms, oldest file ${response.oldest_file_age_ms} ms, freshness unknown, ${response.skipped.length} skipped. Candidate query: search.snapshot_query.v1. Requires live verification.`
      : '';
    snapshotInfo.title = snapshotId || '';
  }
  const buildSnapshot = button('Build snapshot', () => projectAction(async () => {
    if (!view.confirm('Build a candidate snapshot for this trusted workspace? File contents stay in local server memory with no snapshot persistence.')) return;
    const response = await snapshotPost('build', { trusted_workspace: true }, 'Snapshot built');
    if (!response || blocked(response)) return;
    showSnapshot(response);
    candidates.replaceChildren();
  }));
  const searchSnapshot = button('Search snapshot candidates', () => projectAction(async () => {
    candidates.replaceChildren();
    const submitted = query.input.value;
    const id = snapshotId;
    const response = await snapshotPost('search', { query: submitted, snapshot_id: id }, 'Candidate search complete');
    if (!response || blocked(response)) return;
    showSnapshot(response);
    if (submitted !== query.input.value) return show(snapshotStatus, 'HOLD — Search query changed.');
    if (!response.matches.length) show(snapshotStatus, 'No snapshot candidates.');
    renderRows(candidates, response.matches, hit =>
      button([hit.path, hit.line, hit.column].join(':'), () => projectAction(async () => {
        if (submitted !== query.input.value) return show(snapshotStatus, 'HOLD — Search query changed.');
        const connection=response.fabric_connections?.[response.matches.indexOf(hit)];
        const verified = await snapshotPost('verify', { hit, query: submitted, snapshot_id: id }, 'Verified',connection);
        if (!verified || verified.status !== 'OK') {
          if (!verified) show(snapshotStatus, 'HOLD — Candidate verification failed.');
          return;
        }
        if (submitted !== query.input.value) return show(snapshotStatus, 'HOLD — Search query changed.');
        onJump(hit.path, hit.line, hit.column, verified.fabric_open_connection);
      })));
  }));
  const refreshSnapshot = button('Refresh changed files', () => projectAction(async () => {
    const paths = changed.input.value.split(',').map(path => path.trim()).filter(Boolean);
    if (!paths.length) return show(snapshotStatus, 'Enter changed files to refresh.');
    const response = await snapshotPost('refresh', { snapshot_id: snapshotId, changed_paths: paths }, 'Snapshot refreshed');
    if (!response || blocked(response)) return;
    showSnapshot(response);
    candidates.replaceChildren();
  }));
  const clearSnapshot = button('Clear snapshot', () => projectAction(async () => {
    const response = await snapshotPost('clear', {}, 'Snapshot cleared');
    if (!response || blocked(response)) return;
    showSnapshot(response);
    candidates.replaceChildren();
  }));
  searchSnapshot.disabled = refreshSnapshot.disabled = clearSnapshot.disabled = true;
  const preview = button('Preview replacement', () => projectAction(async () => {
    invalidatePreview();
    const submitted = revision;
    const payload = { query: query.input.value, replacement: replacement.input.value };
    show(projectStatus, 'Requesting preview…');
    const response = await post('/api/project/preview', payload, projectStatus, 'Preview ready');
    if (submitted !== revision) return show(projectStatus, 'HOLD — Inputs changed. Request a new preview.');
    if (!response || blocked(response)) return;
    const rows = responseRows(response, 'changes', 'files');
    const hash = response.plan_sha256;
    if (rows) renderRows(previewList, rows, row => element('pre', bounded(row)));
    if(response.skipped?.length){const item=element('li','Excluded files (not modified): '+bounded(response.skipped));previewList.append(item);show(projectStatus,`Preview excludes ${response.skipped.length} skipped files; review before approval.`);}

    if (typeof hash === 'string' && hash.length <= 128) planLabel.textContent = 'Plan SHA-256: ' + hash;
    if (!rows?.length || typeof hash !== 'string' || !/^[a-f0-9]{64}$/i.test(hash)) {
      return show(projectStatus, 'HOLD — Preview requires changes and a valid plan SHA-256.');
    }
    if (response.truncated || rows.length > ROW_LIMIT || rows.some(row => asText(row).length > TEXT_LIMIT) || asText(response.skipped??[]).length>TEXT_LIMIT) {
      return show(projectStatus, 'HOLD — The preview is truncated.');
    }
    plan = hash;
  }));
  const apply = button('Apply preview', () => projectAction(async () => {
    if (!plan || !view.confirm('Apply the displayed replacement preview?\nPlan SHA-256: ' + plan)) return;
    const hash = plan;
    invalidatePreview();
    show(projectStatus, 'Applying…');
    const response = await post('/api/project/apply', { plan_sha256: hash, approved: true }, projectStatus, 'Apply request completed');
    if (!response || blocked(response) || response.status !== "OK") return;
    undoHash = hash;
    undoLabel.textContent = 'Undo plan SHA-256: ' + undoHash;
    if (snapshotId) { candidates.replaceChildren(); show(snapshotStatus, 'Live replacement changed files. Refresh changed files before relying on snapshot candidates.'); }
    notify?.(projectStatus.textContent);
  }));
  const undo = button('Undo applied plan', () => projectAction(async () => {
    if (!undoHash || !view.confirm('Undo the displayed applied plan?\nPlan SHA-256: ' + undoHash)) return;
    invalidatePreview();
    show(projectStatus, 'Undoing…');
    const response = await post('/api/project/undo', { plan_sha256: undoHash, approved: true }, projectStatus, 'Undo request completed');
    if (!response || blocked(response) || response.status !== "OK") return;
    undoHash = null;
    undoLabel.textContent = '';
    if (snapshotId) { candidates.replaceChildren(); show(snapshotStatus, 'Live undo changed files. Refresh changed files before relying on snapshot candidates.'); }
    notify?.(projectStatus.textContent);
  }));
  apply.disabled = undo.disabled = true;
  for (const { input } of [query, replacement]) {
    input.addEventListener('input', () => {
      if (plan) show(projectStatus, 'HOLD — Inputs changed. Request a new preview.');
      invalidatePreview();
    });
  }
  const project = element('section', '', 'stack');
  project.append(element('h2', 'Search and replace', 'panel-title'), query.label, search, results,
    replacement.label, preview, projectStatus, planLabel, previewList, apply, undoLabel, undo,
    buildSnapshot, searchSnapshot, changed.label, refreshSnapshot, clearSnapshot,
    snapshotInfo, snapshotStatus, candidates);

  const tests = element('section', '', 'stack');
  const testStatus = status();
  const testList = element('ul');
  testList.setAttribute('aria-label', 'Discovered tests');
  const output = element('pre');
  output.setAttribute('aria-label', 'Test output');
  const diagnostics = element('ul');
  diagnostics.setAttribute('aria-label', 'Test diagnostics');
  let run = null;
  let testBusy = false;
  let cancelling = false;
  let polling = false;
  let disposed = false;
  let timer;
  let diagnosticCount = 0;
  let outputLength = 0;
  let outputTruncated = false;

  function updateTestButtons() {
    discover.disabled = testBusy || Boolean(run);
    for (const control of testList.querySelectorAll('button')) control.disabled = discover.disabled;
    cancel.disabled = !run || cancelling;
  }
  function appendReport(response) {
    let chunk = response.output ?? response.stdout ?? '';
    if (Array.isArray(chunk)) chunk = chunk.join('\n') + (chunk.length ? '\n' : '');
    if (response.stderr) chunk = asText(chunk) + asText(response.stderr);
    chunk = asText(chunk);
    const remaining = OUTPUT_LIMIT - outputLength;
    if (chunk && remaining > 0) {
      const fragment = chunk.slice(0, remaining);
      output.append(fragment);
      outputLength += fragment.length;
    }
    if (chunk.length > remaining && !outputTruncated) {
      output.append('\n[Additional output omitted]');
      outputTruncated = true;
    }
    const rows = responseRows(response, 'diagnostics') ?? [];
    for (const row of rows.slice(0, Math.max(0, ROW_LIMIT - diagnosticCount))) {
      const item = element('li');
      item.append(locationRow(row));
      diagnostics.append(item);
    }
    if (rows.length && diagnosticCount <= ROW_LIMIT && diagnosticCount + rows.length > ROW_LIMIT) {
      diagnostics.append(element('li', 'Additional diagnostics omitted.'));
    }
    diagnosticCount = Math.min(ROW_LIMIT + 1, diagnosticCount + rows.length);
  }
  function finished(response) {
    return response.done === true || response.finished === true || response.running === false ||
      response.exit_code != null ||
      /^(completed|complete|done|finished|passed|pass|failed|fail|cancelled|canceled|timeout|timed_out|exited|success|succeeded|terminated)$/i.test(response.status ?? '');
  }
  function endRun() {
    view.clearTimeout(timer);
    run = null;
    updateTestButtons();
  }
  async function poll(active) {
    if (disposed || run !== active || cancelling || polling) return;
    polling = true;
    const response = await post('/api/project-tests/poll', { id: active.id, cursor: active.cursor },
      testStatus, 'Test running');
    polling = false;
    if (disposed || run !== active) return;
    if (!response) {
      if (!cancelling) show(testStatus, testStatus.textContent + ' — Polling stopped. Cancel remains available.');
      return;
    }
    appendReport(response);
    if (finished(response)) {
      if (!response.status) show(testStatus, response.exit_code == null ? 'Test finished.' : 'Test exit code: ' + response.exit_code);
      endRun();
      return;
    }
    if (blocked(response)) {
      show(testStatus, testStatus.textContent + ' — Polling stopped. Cancel remains available.');
      return;
    }
    active.cursor = response.next_cursor ?? response.cursor ?? active.cursor;
    if (!cancelling) timer = view.setTimeout(() => poll(active), 500);
  }
  async function runTest(path) {
    if (testBusy || run || !view.confirm('Run this discovered test?\n' + bounded(path))) return;
    testBusy = true;
    updateTestButtons();
    output.replaceChildren();
    diagnostics.replaceChildren();
    diagnosticCount = outputLength = 0;
    outputTruncated = false;
    show(testStatus, 'Starting test…');
    const response = await post('/api/project-tests/run', { path, approved: true }, testStatus, 'Test started');
    testBusy = false;
    if (!disposed && response) {
      appendReport(response);
      if (!blocked(response) && !finished(response)) {
        const id = response.id ?? response.run_id;
        if (typeof id === 'string' && id) {
          run = { id, cursor: response.next_cursor ?? response.cursor ?? 0 };
          timer = view.setTimeout(() => poll(run), 0);
        } else show(testStatus, 'HOLD — Test run ID missing.');
      }
    }
    updateTestButtons();
  }
  const discover = button('Discover tests', async () => {
    if (testBusy || run) return;
    testBusy = true;
    testList.replaceChildren();
    updateTestButtons();
    show(testStatus, 'Discovering tests…');
    const response = await post('/api/project-tests/discover', {}, testStatus, 'Discovery complete');
    if (response && !blocked(response)) {
      const rows = responseRows(response, 'tests');
      if (!rows) show(testStatus, 'HOLD — Test list missing.');
      else if (!rows.length) show(testStatus, 'No tests discovered.');
      else renderRows(testList, rows, row => {
        const path = typeof row === 'string' ? row : row?.path;
        if (typeof path !== 'string' || !path || path.length > TEXT_LIMIT) return element('span', bounded(row));
        const name = row?.name ? bounded(path + ' — ' + row.name) : path;
        if (row?.runnable === false) return element('span', name + ' — HOLD: test is not runnable.');
        return button('Run ' + name, () => runTest(path));
      });
    }
    if (response?.truncated && !blocked(response)) show(testStatus, 'Discovery complete — results truncated by the service.');
    testBusy = false;
    updateTestButtons();
  });
  const cancel = button('Cancel test', async () => {
    if (!run || cancelling) return;
    const active = run;
    cancelling = true;
    updateTestButtons();
    await post('/api/project-tests/cancel', { id: active.id }, testStatus, 'Cancel requested');
    cancelling = false;
    if (run !== active || disposed) return;
    view.clearTimeout(timer);
    timer = view.setTimeout(() => poll(active), 500);
    updateTestButtons();
  });
  cancel.disabled = true;
  tests.append(element('h2', 'Project tests', 'panel-title'), discover, testList, cancel, testStatus, output, diagnostics);
  body.append(project, tests);
  host.append(root);
  return () => {
    disposed = true;
    view.clearTimeout(timer);
    root.remove();
  };
}
