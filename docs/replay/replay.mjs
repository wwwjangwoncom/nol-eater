const UI = {
  en: {
    eyebrow: 'DETERMINISTIC SNAPSHOT TIME-TRAVEL',
    title: 'Time-Travel Replay & Execution Diff',
    lead: 'Scrub any execution snapshot across the timeline and compare two runs side by side. Green nodes prove bit-identical SHA-256 reuse; crimson nodes pinpoint the exact first-fault divergence via trace_localize.',
    runALabel: 'RUN A (BASELINE)',
    runBLabel: 'RUN B (COMPARISON)',
    play: '▶ Play Replay',
    pause: '⏸ Pause',
    reset: '↺ Reset',
    snapshotStep: 'SNAPSHOT TIMELINE',
    legMatch: '● Identical / Reused SHA',
    legDiverge: '● Diverging / Fault Branch',
    legPending: '○ Not Executed Yet',
    diffTitle: 'Per-Node SHA-256 Diff',
    footer: 'NOL-EATER Time-Travel Replay · Atomic rollback on first_fault · 0 external CDNs · ',
    allMatch: (n) => `ALL ${n} EXECUTED NODES MATCH BIT-FOR-BIT · 0 DIVERGENCES · 100% REUSABLE`,
    firstFault: (id, count) => `trace_localize FIRST_FAULT: "${id}" · ${count} diverging node(s) · Rollback preserves last committed state`,
  },
  ko: {
    eyebrow: '결정론 스냅샷 타임트래블',
    title: '실시간 타임트래블 리플레이 & 실행 Diff',
    lead: '타임라인 슬라이더로 실행 스냅샷을 이동하며 두 실행을 비교하세요. 초록 노드는 바이트 동일 SHA-256 재사용을, 빨간 노드는 trace_localize 최초 분기 결함을 즉시 지목합니다.',
    runALabel: '실행 A (기준선)',
    runBLabel: '실행 B (비교 대상)',
    play: '▶ 리플레이 재생',
    pause: '⏸ 일시정지',
    reset: '↺ 초기화',
    snapshotStep: '스냅샷 타임라인',
    legMatch: '● 동일 / 재사용 SHA',
    legDiverge: '● 분기 / 결함 노드',
    legPending: '○ 미실행 스텝',
    diffTitle: '노드별 SHA-256 Diff',
    footer: 'NOL-EATER 타임트래블 리플레이 · first_fault 시 원자적 롤백 · 외부 CDN 0 · ',
    allMatch: (n) => `실행된 ${n}개 노드 전원 바이트 일치 · 분기 0건 · 100% 캐시 재사용 가능`,
    firstFault: (id, count) => `trace_localize 최초 분기(FIRST_FAULT): "${id}" · 분기 노드 ${count}개 · 마지막 정상 상태 보존 롤백`,
  },
};

const GRAPH_NODES = [
  { id: 'n1_ingest', label: '1. Ingest', x: 75, y: 160, deps: [] },
  { id: 'n2_parse', label: '2. Parse AST', x: 215, y: 90, deps: ['n1_ingest'] },
  { id: 'n3_policy', label: '3. Policy Guard', x: 215, y: 230, deps: ['n1_ingest'] },
  { id: 'n4_reduce', label: '4. Reduce SHA', x: 395, y: 90, deps: ['n2_parse'] },
  { id: 'n5_verify', label: '5. P-256 Verify', x: 395, y: 230, deps: ['n3_policy'] },
  { id: 'n6_commit', label: '6. Atomic Commit', x: 605, y: 160, deps: ['n4_reduce', 'n5_verify'] },
];

const RUNS = {
  baseline: {
    name: { en: 'Run #101 · Verified Baseline (v2.0-rc)', ko: '실행 #101 · 검증 기준선 (v2.0-rc)' },
    shas: {
      n1_ingest: 'f6e414d54b2a074b',
      n2_parse: '9b4c201e7f8a3d10',
      n3_policy: '567dacf4550d7ca0',
      n4_reduce: '2cf24dba5fb0a30e',
      n5_verify: '82b2912509c5b70d',
      n6_commit: '19bb6904da4ddd25',
    },
  },
  warm_reuse: {
    name: { en: 'Run #102 · Warm Cache Reuse (Rust)', ko: '실행 #102 · Warm 캐시 재사용 (Rust)' },
    shas: {
      n1_ingest: 'f6e414d54b2a074b',
      n2_parse: '9b4c201e7f8a3d10',
      n3_policy: '567dacf4550d7ca0',
      n4_reduce: '2cf24dba5fb0a30e',
      n5_verify: '82b2912509c5b70d',
      n6_commit: '19bb6904da4ddd25',
    },
  },
  parser_drift: {
    name: { en: 'Run #103 · Mutated AST Branch (Fault at n2)', ko: '실행 #103 · AST 변이 분기 (n2 결함)' },
    shas: {
      n1_ingest: 'f6e414d54b2a074b',
      n2_parse: 'e71a00ff9941bc02',
      n3_policy: '567dacf4550d7ca0',
      n4_reduce: 'd404559f602eab6f',
      n5_verify: '82b2912509c5b70d',
      n6_commit: 'ff9201aa3c88e109',
    },
  },
  policy_tamper: {
    name: { en: 'Run #104 · Unsigned Pack Rejection (Fault at n5)', ko: '실행 #104 · 미서명 팩 거부 (n5 결함)' },
    shas: {
      n1_ingest: 'f6e414d54b2a074b',
      n2_parse: '9b4c201e7f8a3d10',
      n3_policy: '567dacf4550d7ca0',
      n4_reduce: '2cf24dba5fb0a30e',
      n5_verify: '0000deadbeef4031',
      n6_commit: '0000rolledback00',
    },
  },
};

let lang = localStorage.getItem('nol_lang') === 'ko' ? 'ko' : 'en';
let runAKey = 'baseline';
let runBKey = 'parser_drift';
let step = 6;
let timer = null;

const btnLang = document.getElementById('btnLang');
const btnContrast = document.getElementById('btnContrast');
const runASel = document.getElementById('runASelect');
const runBSel = document.getElementById('runBSelect');
const slider = document.getElementById('stepSlider');
const stepLabel = document.getElementById('stepLabel');
const stepTicks = document.getElementById('stepTicks');
const btnPlay = document.getElementById('btnPlay');
const btnReset = document.getElementById('btnReset');
const svg = document.getElementById('diffSvg');
const banner = document.getElementById('faultBanner');
const diffRows = document.getElementById('diffRows');

function applyContrast(high) {
  if (high) document.documentElement.setAttribute('data-contrast', 'high');
  else document.documentElement.removeAttribute('data-contrast');
  btnContrast.classList.toggle('active', high);
  localStorage.setItem('nol_contrast', high ? 'high' : 'normal');
}

function populateSelects() {
  [runASel, runBSel].forEach((sel, idx) => {
    const cur = idx === 0 ? runAKey : runBKey;
    sel.innerHTML = '';
    Object.entries(RUNS).forEach(([k, v]) => {
      const opt = document.createElement('option');
      opt.value = k;
      opt.textContent = v.name[lang];
      if (k === cur) opt.selected = true;
      sel.appendChild(opt);
    });
  });
}

function render() {
  const s = UI[lang];
  document.documentElement.lang = lang === 'ko' ? 'ko' : 'en';
  btnLang.textContent = lang === 'ko' ? 'KR' : 'EN';
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const k = el.getAttribute('data-i18n');
    if (typeof s[k] === 'string') el.textContent = s[k];
  });
  btnPlay.textContent = timer ? s.pause : s.play;
  populateSelects();

  stepLabel.textContent = `Step ${step} / ${GRAPH_NODES.length}`;
  stepTicks.innerHTML = '';
  GRAPH_NODES.forEach((n, idx) => {
    const sp = document.createElement('span');
    sp.textContent = `t=${idx + 1} ${n.id.split('_')[1]}`;
    if (idx + 1 <= step) sp.className = 'active';
    stepTicks.appendChild(sp);
  });

  const runA = RUNS[runAKey].shas;
  const runB = RUNS[runBKey].shas;

  const statuses = GRAPH_NODES.map((n, idx) => {
    if (idx + 1 > step) return 'pending';
    return runA[n.id] === runB[n.id] ? 'match' : 'diverge';
  });

  // Render SVG DAG
  const NS = 'http://www.w3.org/2000/svg';
  svg.innerHTML = '';

  // Edges
  GRAPH_NODES.forEach((n, idx) => {
    n.deps.forEach((depId) => {
      const src = GRAPH_NODES.find((x) => x.id === depId);
      const st = statuses[idx];
      const line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', String(src.x + 62));
      line.setAttribute('y1', String(src.y));
      line.setAttribute('x2', String(n.x - 62));
      line.setAttribute('y2', String(n.y));
      line.setAttribute('stroke', st === 'diverge' ? '#ff6b7d' : st === 'match' ? '#4de0a6' : '#33506c');
      line.setAttribute('stroke-width', st === 'diverge' ? '3.5' : '2.2');
      if (st === 'pending') line.setAttribute('stroke-dasharray', '5 5');
      svg.appendChild(line);
    });
  });

  // Nodes
  GRAPH_NODES.forEach((n, idx) => {
    const st = statuses[idx];
    const g = document.createElementNS(NS, 'g');
    const fill = st === 'diverge' ? '#3a111c' : st === 'match' ? '#0c2c23' : '#101d2e';
    const stroke = st === 'diverge' ? '#ff6b7d' : st === 'match' ? '#4de0a6' : '#ffd28b';

    const rect = document.createElementNS(NS, 'rect');
    rect.setAttribute('x', String(n.x - 62));
    rect.setAttribute('y', String(n.y - 28));
    rect.setAttribute('width', '124');
    rect.setAttribute('height', '56');
    rect.setAttribute('rx', '10');
    rect.setAttribute('fill', fill);
    rect.setAttribute('stroke', stroke);
    rect.setAttribute('stroke-width', st === 'diverge' ? '2.6' : '1.8');
    g.appendChild(rect);

    const t1 = document.createElementNS(NS, 'text');
    t1.setAttribute('x', String(n.x));
    t1.setAttribute('y', String(n.y - 5));
    t1.setAttribute('text-anchor', 'middle');
    t1.setAttribute('fill', '#ecf7ff');
    t1.setAttribute('font-size', '12');
    t1.setAttribute('font-weight', '700');
    t1.textContent = n.label;
    g.appendChild(t1);

    const t2 = document.createElementNS(NS, 'text');
    t2.setAttribute('x', String(n.x));
    t2.setAttribute('y', String(n.y + 14));
    t2.setAttribute('text-anchor', 'middle');
    t2.setAttribute('fill', st === 'diverge' ? '#ff9aa7' : st === 'match' ? '#82f5e8' : '#ffd28b');
    t2.setAttribute('font-size', '10.5');
    t2.setAttribute('font-family', 'Consolas, monospace');
    t2.textContent = st === 'pending' ? 'PENDING' : st === 'match' ? `✓ ${runB[n.id].slice(0, 8)}` : `✕ ${runB[n.id].slice(0, 8)}`;
    g.appendChild(t2);

    svg.appendChild(g);
  });

  // Fault banner
  const diverging = GRAPH_NODES.filter((_, i) => statuses[i] === 'diverge');
  if (diverging.length === 0) {
    banner.className = 'fault-banner ok';
    banner.textContent = s.allMatch(step);
  } else {
    banner.className = 'fault-banner fault';
    banner.textContent = s.firstFault(diverging[0].id, diverging.length);
  }

  // Diff rows
  diffRows.innerHTML = '';
  GRAPH_NODES.forEach((n, idx) => {
    const st = statuses[idx];
    const row = document.createElement('div');
    row.className = `diff-item ${st}`;
    const head = document.createElement('div');
    head.className = 'diff-head';
    const name = document.createElement('span');
    name.textContent = `${n.label} (${n.id})`;
    const bdg = document.createElement('span');
    bdg.className = `badge ${st === 'match' ? 'green' : st === 'diverge' ? 'red' : 'gold'}`;
    bdg.textContent = st === 'match' ? 'MATCH' : st === 'diverge' ? 'DIVERGED' : 'PENDING';
    head.append(name, bdg);

    const shas = document.createElement('div');
    shas.className = 'diff-shas';
    shas.textContent = st === 'pending'
      ? 'Not yet executed at this snapshot step'
      : `A: ${runA[n.id]}… | B: ${runB[n.id]}…`;
    row.append(head, shas);
    diffRows.appendChild(row);
  });
}

btnLang.addEventListener('click', () => {
  lang = lang === 'en' ? 'ko' : 'en';
  localStorage.setItem('nol_lang', lang);
  render();
});
btnContrast.addEventListener('click', () => {
  applyContrast(document.documentElement.getAttribute('data-contrast') !== 'high');
});
runASel.addEventListener('change', (e) => { runAKey = e.target.value; render(); });
runBSel.addEventListener('change', (e) => { runBKey = e.target.value; render(); });
slider.addEventListener('input', (e) => { step = Number(e.target.value); render(); });
btnReset.addEventListener('click', () => {
  if (timer) { clearInterval(timer); timer = null; }
  step = 1;
  slider.value = '1';
  render();
});
btnPlay.addEventListener('click', () => {
  if (timer) {
    clearInterval(timer);
    timer = null;
    render();
    return;
  }
  if (step >= GRAPH_NODES.length) step = 1;
  slider.value = String(step);
  render();
  timer = setInterval(() => {
    step++;
    if (step > GRAPH_NODES.length) {
      clearInterval(timer);
      timer = null;
      step = GRAPH_NODES.length;
    }
    slider.value = String(step);
    render();
  }, 650);
});

applyContrast(localStorage.getItem('nol_contrast') === 'high');
render();
