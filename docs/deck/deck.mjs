const SLIDES = [
  {
    tag: 'SLIDE 01 · VISION',
    title: { en: 'NOL-EATER: Let AI click once too.', ko: 'NOL-EATER: AI도 한 번만 클릭하게 하라.' },
    lead: { en: 'Your agent rewrites the same code every run. NOL-EATER wires it once: 0.40 s, 0 LLM calls, same SHA-256 in Python, JS, Rust & C++.', ko: '에이전트가 매번 같은 코드를 다시 짭니다. NOL-EATER는 한 번 연결해 0.40초·LLM 0회·4언어 동일 SHA-256으로 실행합니다.' },
    image: { src: '../social/brand/thumb-01-launch.png', caption: 'Measured End-to-End Speedup: 22.91s → 0.40s (5,580% faster) · Runtime LLM 0' },
    points: [
      { k: '5,580% Faster', v: '22.91s standard AI rerun vs 0.40s locked NOL-EATER graph.' },
      { k: '4 Languages · 72/72 SHA', v: 'Python, Node.js, Rust, and C++ produce identical byte receipts.' },
      { k: 'Runtime LLM = 0', v: 'Zero token burn and zero prompt drift on repeated workflows.' },
    ],
  },
  {
    tag: 'SLIDE 02 · THE PROBLEM',
    title: { en: 'Agents Rewrite the Same Code Every Run', ko: '에이전트는 매 실행마다 같은 코드를 다시 짠다' },
    lead: { en: 'Repetitive parsing, CI cache checks, triage, and media verification burn thousands of dollars in tokens while introducing silent non-deterministic failures.', ko: '반복적인 파싱, CI 캐시 확인, 장애 트리아지, 미디어 검증에 매번 LLM 토큰이 소모되고 비결정론 오류가 누적됩니다.' },
    points: [
      { k: 'Latency Tax', v: '20+ seconds per routine task waiting on LLM generation.' },
      { k: 'Token Burn', v: 'Teams pay repeatedly for deterministic steps that never change.' },
      { k: 'Audit Gap', v: 'No cryptographic proof that run #102 matched run #101.' },
    ],
  },
  {
    tag: 'SLIDE 03 · THE SOLUTION',
    title: { en: 'Compile Workflows Into Content-Addressed DAGs', ko: '워크플로를 콘텐츠 주소 DAG로 컴파일' },
    lead: { en: 'Run locked nodes via nol.py / nol.mjs or index approved directories with nol.pyz without executing repo code. Pure topological layers with automatic cache reuse.', ko: 'nol.py / nol.mjs로 잠금 노드를 실행하거나 nol.pyz로 레포 코드 실행 없이 SHA-256 인덱싱·캐시 재사용을 수행합니다.' },
    points: [
      { k: '30-Sec Quickstart', v: 'python nol.py run demo.add_one.v1 → SHA 73475cb4… (0 LLM).' },
      { k: 'Declarative Ops', v: 'Data-only join / sha / check reductions prevent arbitrary code.' },
      { k: 'Atomic Commit', v: 'State updates only on full pass; failures keep previous bytes.' },
    ],
  },
  {
    tag: 'SLIDE 04 · MEASURED SPEEDUP',
    title: { en: '22.91s → 0.40s (5,580% Faster)', ko: '22.91초 → 0.40초 (5,580% 가속)' },
    lead: { en: 'Verified end-to-end speedup plus 201 real batch jobs completed in 22.9ms and sub-millisecond 1-file warm reuse across all 4 kernels.', ko: '실측 종단 가속과 201건 실무 배치 22.9ms 처리, 그리고 1파일 1ms 미만 warm 재사용을 입증했습니다.' },
    image: { src: '../social/brand/thumb-02-4lang.png', caption: '4-Language Parity Card: Python 0.94ms · Rust 1.07ms · C++ 1.09ms · JS 2.29ms' },
    points: [
      { k: 'Python Warm (1 file)', v: '0.94ms warm vs 4.73ms cold (SHA f6e414d5…).' },
      { k: 'Rust & C++ Warm', v: 'Rust 1.07ms · C++ 1.09ms · JS 2.29ms (identical SHA).' },
      { k: 'Zero Cloud Latency', v: '100% local execution with zero network dependency.' },
    ],
  },
  {
    tag: 'SLIDE 05 · 4-LANGUAGE PARITY & BENCHMARKS',
    title: { en: 'Python · JS · Rust · C++ Bit-Identical', ko: 'Python · JS · Rust · C++ 바이트 완전 일치' },
    lead: { en: 'Four independent kernels share one host contract and pass 72/72 parity checks plus 5,000 seeded fuzz tests (seed 120015) with 0 divergences.', ko: '4개의 독립 커널이 단일 호스트 계약을 공유하며 72/72 패리티와 시드 120015 퍼징 5,000건을 불일치 0건으로 통과했습니다.' },
    image: { src: 'assets/bench-dashboard.png', caption: 'Live Benchmark Dashboard: 30-pair raw p50/p95/p99 boxplots + 99.8% reuse' },
    points: [
      { k: 'Edge-Case Hardened', v: 'Malformed UTF-8, CRLF, Windows long paths, concurrent writes.' },
      { k: 'Unified RC Merge', v: 'rc/v2.0-unified (63a395e) merged 62 files with 0 conflicts.' },
      { k: 'Transparent Bench', v: 'All 30 cold/warm samples published raw in bench_v2_rc.json.' },
    ],
  },
  {
    tag: 'SLIDE 06 · INCREMENTAL REUSE',
    title: { en: '99.8% Incremental DAG Reuse at 1,000 Nodes', ko: '1,000노드 DAG에서 99.8% 증분 재사용' },
    lead: { en: 'In a 1,000-node / 10,000-edge two-layer DAG, mutating 1 root re-executes only 2 nodes (root + direct child), reusing 998 nodes across all 4 backends.', ko: '1,000노드·10,000엣지 DAG에서 루트 1개 변경 시 2개 노드만 재실행하고 998개(99.8%)를 4개 백엔드 모두에서 재사용합니다.' },
    image: { src: '../social/brand/thumb-03-reuse.png', caption: '998 / 1,000 nodes reused on 1-root mutation · 999 / 1,000 (99.9%) on 1-edge edit' },
    points: [
      { k: '99.8% Root Mutation', v: '998 / 1,000 nodes skipped cleanly on verified fingerprint hit.' },
      { k: '99.9% Edge Change', v: 'Dependency-only edits reuse 999 / 1,000 nodes.' },
      { k: 'Zero Stale Reads', v: 'Every cache entry is bound to canonical upstream SHA-256.' },
    ],
  },
  {
    tag: 'SLIDE 07 · TIME-TRAVEL & FAULT PINPOINT',
    title: { en: 'trace_localize + Atomic Rollback', ko: 'trace_localize 최초 결함 지목 + 원자적 롤백' },
    lead: { en: 'When an upstream output drifts, trace_localize identifies the earliest layer-ordered discrepancy and preserves the last valid state byte-for-byte.', ko: '상위 출력이 변이되면 trace_localize가 계층 정렬 기준 최초 불일치 노드를 지목하고 마지막 정상 상태를 바이트 단위로 보존합니다.' },
    image: { src: 'assets/replay-diff.png', caption: 'Time-Travel Replay UI: Green reused nodes vs Crimson first-fault branch' },
    points: [
      { k: 'Red / Green Diff UI', v: 'Interactive snapshot slider compares any two runs visually.' },
      { k: 'Zero Silent Corruption', v: 'Failed graphs never overwrite .nol-v2/graph.json.' },
      { k: 'T14 Handoff Ledger', v: 'Append-only capture rejects dangling parent references.' },
    ],
  },
  {
    tag: 'SLIDE 08 · SECURITY MODEL',
    title: { en: 'ECDSA P-256 Signed Packs & Strict Boundaries', ko: 'ECDSA P-256 서명 팩과 엄격한 보안 경계' },
    lead: { en: 'Packs are declarative data manifests signed with ECDSA P-256 SHA-256 against pinned public keys. 20/20 adversarial boundary tests rejected.', ko: '고정 공개키 기반 ECDSA P-256 서명 데이터 전용 팩으로 20/20 공격 입력(경로 탈출·하드링크·임의 명령)을 거부합니다.' },
    points: [
      { k: '20/20 Guard Rejects', v: 'Blocks path traversal, hardlinks, corrupt ledgers, arbitrary exec.' },
      { k: 'Strict Web CSP', v: 'default-src \'none\', 0 external CDNs across all studio pages.' },
      { k: 'Honest Trust Scope', v: 'Explicitly documented as app-level validation, not an OS VM.' },
    ],
  },
  {
    tag: 'SLIDE 09 · MCP & NOL-HUB',
    title: { en: '1-Block MCP Stdio + Signed Node Hub', ko: '1블록 MCP Stdio + 서명 노드 허브' },
    lead: { en: 'Drop NOL-EATER into Claude, Cursor, or Codex via read-only MCP stdio (node nol-mcp.mjs or nol.pyz mcp serve). Assemble pipelines in nol-hub with 1-click SHA chaining.', ko: '읽기 전용 MCP stdio(node nol-mcp.mjs 또는 nol.pyz mcp serve)로 에이전트에 즉시 연결하고 nol-hub에서 원클릭으로 조립합니다.' },
    points: [
      { k: 'Read-Only MCP', v: 'Exposes nol_sha and nol_run; 256-entry cache, no write side-effects.' },
      { k: 'nol-hub Prototype', v: '12 verified nodes with live search, filters, and SHA badges.' },
      { k: '10 Practical Workflows', v: 'CI cache, dedupe, media verify, HTTP 503 triage, QA gates.' },
    ],
  },
  {
    tag: 'SLIDE 10 · 135-NODE UNIVERSE & 100K LOD',
    title: { en: '100,000 Nodes · 38 Constellations · 0.348ms p95', ko: '10만 노드 · 38개 성좌 · 0.348ms p95' },
    lead: { en: 'Interactive Canvas LOD viewer smoothly zooms from macro constellation overview down to individual node receipts with 0 label collisions.', ko: 'Canvas LOD 뷰어가 38개 성좌의 10만 노드를 0.348ms p95로 렌더링하며 라벨 겹침 0건으로 줌인/줌아웃합니다.' },
    image: { src: 'assets/demo-universe-135.png', caption: 'Interactive Demo v3: 135-Node Radial Universe & 100K-Node Canvas LOD' },
    points: [
      { k: 'Zero External Libs', v: 'Pure vanilla Canvas + ES modules; 89.7 KB total v3 JS bundle.' },
      { k: '4-Viewport Verified', v: '390x844, 768x1024, 1440x900, 1920x1080 (40/40 Chromium QA).' },
      { k: 'Ctrl+K Palette', v: 'Instant node jump, EN/KR toggle, and High-Contrast mode.' },
    ],
  },
  {
    tag: 'SLIDE 11 · ECONOMIC IMPACT (ROI)',
    title: { en: 'Turn Recurring Token Spend Into One-Time Wiring', ko: '반복 토큰 비용을 1회 연결 비용으로 전환' },
    lead: { en: 'Interactive ROI simulator models monthly/annual API savings and break-even days across 50%–99.8% reuse rates with transparent assumptions.', ko: '인터랙티브 ROI 계산기가 50%–99.8% 재사용률별 월/연 절감액과 손익분기점을 투명한 수식으로 시뮬레이션합니다.' },
    points: [
      { k: 'Model Example ($6K/mo @ 90%)', v: '$5,400/mo saved · $64,800/yr · 8.3-day break-even (editable model).' },
      { k: '99.8% Reuse Preset', v: 'Anchored to verified 1,000-node incremental DAG reuse receipt.' },
      { k: 'Commercial Traction', v: 'Pre-launch (Pending verification after public GitHub release).' },
    ],
  },
  {
    tag: 'SLIDE 12 · ROADMAP & CALL TO ACTION',
    title: { en: 'v2.0-rc Verified Today → v3.0 Multi-OS & Hub', ko: 'v2.0-rc 검증 완료 → v3.0 멀티OS & 공개 허브' },
    lead: { en: 'v2.0-rc backend (15/15) + frontend (15/15) + v3 Studio (20/20) are verified offline. Next: Linux/macOS binaries, persistent Rust daemon, and public nol-hub.', ko: 'v2.0-rc 백엔드·프론트엔드·v3 스튜디오 오프라인 검증 완료. 다음 단계는 Linux/macOS 빌드, 상주 Rust 데몬, 공개 nol-hub입니다.' },
    points: [
      { k: 'Interactive Demo v3', v: 'Wire locked nodes locally and verify <1ms SHA-256 receipts.' },
      { k: 'Benchmarks & Dataroom', v: 'Inspect 30-pair raw bench_v2_rc.json and due diligence docs.' },
      { k: 'GitHub Repository', v: 'github.com/wwwjangwoncom/nol-eater (MIT License, launch ready).' },
    ],
    links: [
      { label: 'Launch Demo v3', href: '../demo/index.html?mode=wire' },
      { label: 'View Benchmarks', href: '../benchmarks/index.html' },
      { label: 'Investor Dataroom', href: '../investor/index.html' },
      { label: 'GitHub Repo ↗', href: 'https://github.com/wwwjangwoncom/nol-eater', external: true },
    ],
  },
];

let lang = localStorage.getItem('nol_lang') === 'ko' ? 'ko' : 'en';
let current = 0;

const root = document.getElementById('slidesRoot');
const counter = document.getElementById('slideCounter');
const fill = document.getElementById('progressFill');
const btnPrev = document.getElementById('btnPrev');
const btnNext = document.getElementById('btnNext');
const btnLang = document.getElementById('btnLang');
const btnContrast = document.getElementById('btnContrast');
const btnPrint = document.getElementById('btnPrint');

function applyContrast(high) {
  if (high) document.documentElement.setAttribute('data-contrast', 'high');
  else document.documentElement.removeAttribute('data-contrast');
  btnContrast.classList.toggle('active', high);
  localStorage.setItem('nol_contrast', high ? 'high' : 'normal');
}

function render() {
  document.documentElement.lang = lang === 'ko' ? 'ko' : 'en';
  btnLang.textContent = lang === 'ko' ? 'KR' : 'EN';
  const hint = document.querySelector('[data-i18n="hint"]');
  if (hint) {
    hint.textContent = lang === 'ko'
      ? '키보드: ← / → 또는 Space 이동 · Home / End 처음·끝 · PDF 버튼으로 12장 전체 인쇄'
      : 'Keyboard: ← / → or Space to navigate · Home / End to jump · Click PDF to print all 12 slides';
  }

  root.innerHTML = '';
  SLIDES.forEach((sl, idx) => {
    const sec = document.createElement('section');
    sec.className = 'slide' + (idx === current ? ' active' : '');
    sec.setAttribute('aria-label', `Slide ${idx + 1} of ${SLIDES.length}`);

    const top = document.createElement('div');
    top.className = 'slide-top';
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = sl.tag;
    const num = document.createElement('span');
    num.className = 'slide-num';
    num.textContent = `${String(idx + 1).padStart(2, '0')} / ${SLIDES.length}`;
    top.append(badge, num);

    const body = document.createElement('div');
    const h1 = document.createElement(idx === current ? 'h1' : 'h2');
    h1.className = 'slide-title';
    h1.textContent = sl.title[lang];
    const lead = document.createElement('p');
    lead.className = 'slide-lead';
    lead.textContent = sl.lead[lang];

    const pts = document.createElement('div');
    pts.className = 'slide-points';
    sl.points.forEach((pt) => {
      const box = document.createElement('div');
      box.className = 'slide-point';
      const st = document.createElement('strong');
      st.textContent = pt.k;
      const p = document.createElement('p');
      p.textContent = pt.v;
      box.append(st, p);
      pts.appendChild(box);
    });

    if (sl.image) {
      const split = document.createElement('div');
      split.className = 'slide-body-split';
      const left = document.createElement('div');
      left.append(h1, lead);
      const fig = document.createElement('figure');
      fig.className = 'slide-visual';
      const img = document.createElement('img');
      img.src = sl.image.src;
      img.alt = sl.image.caption;
      const cap = document.createElement('figcaption');
      cap.textContent = sl.image.caption;
      fig.append(img, cap);
      split.append(left, fig);
      body.append(split, pts);
    } else {
      body.append(h1, lead, pts);
    }

    if (sl.links) {
      const lrow = document.createElement('div');
      lrow.className = 'slide-links';
      sl.links.forEach((lk) => {
        const a = document.createElement('a');
        a.className = 'btn btn-primary';
        a.href = lk.href;
        a.textContent = lk.label;
        if (lk.external) {
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
        }
        lrow.appendChild(a);
      });
      body.appendChild(lrow);
    }

    const foot = document.createElement('div');
    foot.className = 'slide-foot';
    foot.innerHTML = '<span>NOL-EATER · Let AI click once too.</span><span>0 External CDNs · Fact-Verified v2.0-rc</span>';

    sec.append(top, body, foot);
    root.appendChild(sec);
  });

  counter.textContent = `${current + 1} / ${SLIDES.length}`;
  fill.style.width = `${((current + 1) / SLIDES.length) * 100}%`;
  btnPrev.disabled = current === 0;
  btnNext.disabled = current === SLIDES.length - 1;
}

function go(delta) {
  const next = Math.max(0, Math.min(SLIDES.length - 1, current + delta));
  if (next !== current) {
    current = next;
    render();
  }
}

btnPrev.addEventListener('click', () => go(-1));
btnNext.addEventListener('click', () => go(1));
btnPrint.addEventListener('click', () => window.print());
btnLang.addEventListener('click', () => {
  lang = lang === 'en' ? 'ko' : 'en';
  localStorage.setItem('nol_lang', lang);
  render();
});
btnContrast.addEventListener('click', () => {
  applyContrast(document.documentElement.getAttribute('data-contrast') !== 'high');
});

window.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowRight' || e.key === ' ' || e.key === 'PageDown') { e.preventDefault(); go(1); }
  else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(-1); }
  else if (e.key === 'Home') { e.preventDefault(); current = 0; render(); }
  else if (e.key === 'End') { e.preventDefault(); current = SLIDES.length - 1; render(); }
});

applyContrast(localStorage.getItem('nol_contrast') === 'high');
render();
