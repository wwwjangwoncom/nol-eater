const UI = {
  en: {
    eyebrow: 'SIGNED DATA-ONLY NODE REGISTRY PROTOTYPE',
    title: 'nol-hub · Deterministic Node Marketplace',
    lead: 'Browse 12 verified deterministic nodes with P-256 signed SHA-256 badges. Click "Connect to Graph" to wire nodes into your live local execution pipeline and compute the chained SHA-256 receipt.',
    searchPh: 'Search nodes (e.g. sha, cache, mcp, video, triage)...',
    trayEyebrow: 'LIVE GRAPH SIMULATION',
    trayTitle: 'Connected Pipeline',
    clearBtn: 'Clear',
    nodesWired: 'Nodes wired',
    estLatency: 'Est. warm latency',
    llmCalls: 'Runtime LLM calls',
    chainSha: 'CHAINED SHA-256 RECEIPT',
    openDemo: 'Open in Live Wire Lab ↗',
    connect: '+ Connect to Graph',
    connected: '✓ Connected (Detach)',
    emptyTray: 'Click "+ Connect to Graph" on any node card to assemble a deterministic chain.',
    allCat: 'All (12)',
    footer: 'nol-hub UI Prototype · ECDSA P-256 content-addressed manifests · 0 external CDNs · ',
  },
  ko: {
    eyebrow: '서명된 데이터 전용 노드 레지스트리 프로토타입',
    title: 'nol-hub · 결정론 노드 마켓플레이스',
    lead: 'P-256 서명 SHA-256 배지가 부여된 12개 실무 결정론 노드를 검색·필터링하고, 원클릭 "그래프에 연결"로 로컬 파이프라인 체인과 SHA-256 영수증을 즉시 시뮬레이션하세요.',
    searchPh: '노드 검색 (예: sha, cache, mcp, video, triage)...',
    trayEyebrow: '실시간 그래프 시뮬레이션',
    trayTitle: '연결된 파이프라인',
    clearBtn: '초기화',
    nodesWired: '연결된 노드',
    estLatency: '예상 Warm 지연',
    llmCalls: '런타임 LLM 호출',
    chainSha: '체인 SHA-256 영수증',
    openDemo: '라이브 와이어 랩에서 열기 ↗',
    connect: '+ 그래프에 연결',
    connected: '✓ 연결됨 (분리)',
    emptyTray: '노드 카드의 "+ 그래프에 연결"을 클릭해 결정론 체인을 조립하세요.',
    allCat: '전체 (12)',
    footer: 'nol-hub UI 프로토타입 · ECDSA P-256 콘텐츠 주소 매니페스트 · 외부 CDN 0 · ',
  },
};

const NODES = [
  { id: 'repo.file_sha_index.v1', cat: 'Core', ms: 0.94, sha: 'f6e414d54b2a074b', parity: '4/4', desc: { en: 'Indexes approved local files into content-addressed SHA-256 nodes without executing repo code.', ko: '승인된 로컬 파일을 코드 실행 없이 SHA-256 노드로 인덱싱합니다.' } },
  { id: 'ci.cache_fingerprint.v1', cat: 'DevOps', ms: 0.42, sha: '9b4c201e7f8a3d10', parity: '4/4', desc: { en: 'Computes deterministic lockfile + source tree digest to skip redundant CI build stages.', ko: '락파일과 소스 트리의 결정론 다이제스트를 계산해 중복 CI 빌드를 생략합니다.' } },
  { id: 'fs.dedupe_quarantine.v1', cat: 'Files', ms: 0.68, sha: '3e8a91c40d2b7f55', parity: '4/4', desc: { en: 'Detects byte-identical duplicate files and isolates them with rollback-safe receipts.', ko: '바이트 단위 중복 파일을 탐지해 롤백 가능한 영수증으로 격리합니다.' } },
  { id: 'media.frame_manifest.v1', cat: 'Media', ms: 1.15, sha: 'c72f44b819e60a21', parity: '4/4', desc: { en: 'Hashes rendered MP4/PNG frames and verifies ffmpeg decode integrity deterministically.', ko: '렌더링된 MP4/PNG 프레임을 해싱하고 ffmpeg 디코드 무결성을 결정론 검증합니다.' } },
  { id: 'http.triage_503.v1', cat: 'Ops', ms: 0.35, sha: '81d0a7f3e4c92b66', parity: '4/4', desc: { en: 'Classifies HTTP 503/429 retry bursts into structured incident payloads with 0 LLM calls.', ko: 'HTTP 503/429 재시도 폭증을 LLM 호출 없이 구조화된 장애 페이로드로 분류합니다.' } },
  { id: 'test.runner_gate.v1', cat: 'QA', ms: 0.88, sha: '5f19c8e2a74b0d93', parity: '4/4', desc: { en: 'Verifies unit test exit status + canonical stdout receipt before allowing state commit.', ko: '유닛 테스트 종료 코드와 표준 출력 영수증을 검증한 뒤 상태 커밋을 허용합니다.' } },
  { id: 'graph.trace_localize.v1', cat: 'Core', ms: 0.19, sha: 'a29e6c14f803d5b7', parity: '4/4', desc: { en: 'Pinpoints the earliest layer-ordered diverging node and rolls back failed commits.', ko: '계층 정렬 기준 최초 불일치 노드를 지목하고 실패 커밋을 자동 롤백합니다.' } },
  { id: 'universe.auto_capture.v1', cat: 'Ledger', ms: 0.74, sha: '2d0857f9c4e18a32', parity: '4/4', desc: { en: 'T14 append-only handoff ledger that rejects dangling parent references across 4 languages.', ko: '고아 부모 참조를 차단하는 T14 추가 전용 핸드오프 원장(4언어 일치).' } },
  { id: 'demo.visual_gate.v1', cat: 'QA', ms: 0.51, sha: 'b705c2e481a9f03c', parity: '4/4', desc: { en: 'T15/T16 visual gate enforcing 0 overlaps, 0 clipping, 0 console errors, and 0 external CDNs.', ko: '겹침 0·클리핑 0·콘솔 오류 0·외부 CDN 0을 강제하는 T15/T16 시각 게이트.' } },
  { id: 'mcp.stdio_cache.v1', cat: 'MCP', ms: 0.28, sha: '82b2912509c5b70d', parity: '4/4', desc: { en: 'Read-only MCP stdio bridge with 256-entry in-memory cache and tamper rejection.', ko: '256엔트리 캐시와 변조 거부를 갖춘 읽기 전용 MCP stdio 브리지.' } },
  { id: 'pack.p256_verify.v1', cat: 'Security', ms: 0.62, sha: '567dacf4550d7ca0', parity: '4/4', desc: { en: 'Verifies ECDSA P-256 raw r||s signature and canonical manifest SHA before pack install.', ko: '팩 설치 전 ECDSA P-256 서명과 정규 매니페스트 SHA를 검증합니다.' } },
  { id: 'notion.chat_room.v1', cat: 'Ops', ms: 0.46, sha: 'ee6d890a09a6ba83', parity: '4/4', desc: { en: 'Offline-pure Notion room snapshot poller and scoped dedup-SHA post payload builder.', ko: '오프라인 순수 노션 단톡 스냅샷 폴러 및 중복 방지 SHA 페이로드 빌더.' } },
];

const CATEGORIES = ['All', 'Core', 'DevOps', 'QA', 'Ops', 'MCP', 'Security', 'Media', 'Files', 'Ledger'];

let lang = localStorage.getItem('nol_lang') === 'ko' ? 'ko' : 'en';
let activeCat = 'All';
let query = '';
let wired = ['repo.file_sha_index.v1', 'graph.trace_localize.v1'];

const btnLang = document.getElementById('btnLang');
const btnContrast = document.getElementById('btnContrast');
const searchEl = document.getElementById('hubSearch');
const catEl = document.getElementById('catFilters');
const gridEl = document.getElementById('nodeGrid');
const listEl = document.getElementById('connectedList');
const countEl = document.getElementById('wiredCount');
const msEl = document.getElementById('wiredMs');
const shaEl = document.getElementById('wiredSha');
const clearBtn = document.getElementById('btnClearGraph');

function applyContrast(high) {
  if (high) document.documentElement.setAttribute('data-contrast', 'high');
  else document.documentElement.removeAttribute('data-contrast');
  btnContrast.classList.toggle('active', high);
  localStorage.setItem('nol_contrast', high ? 'high' : 'normal');
}

async function computeChainSha(ids) {
  if (!ids.length) return 'empty-graph';
  const payload = ids.map((id) => {
    const n = NODES.find((x) => x.id === id);
    return `${id}:${n?.sha || ''}`;
  }).join('->');
  if (crypto?.subtle) {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(payload));
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
  }
  // Fallback deterministic hex if subtle unavailable
  let h = 2166136261;
  for (let i = 0; i < payload.length; i++) h = Math.imul(h ^ payload.charCodeAt(i), 16777619);
  return (h >>> 0).toString(16).padStart(8, '0').repeat(8);
}

async function renderTray() {
  const s = UI[lang];
  listEl.innerHTML = '';
  if (!wired.length) {
    const emp = document.createElement('div');
    emp.className = 'tray-empty';
    emp.textContent = s.emptyTray;
    listEl.appendChild(emp);
  } else {
    wired.forEach((id, idx) => {
      const item = document.createElement('div');
      item.className = 'wired-item';
      const span = document.createElement('span');
      span.textContent = `${idx + 1}. ${id}`;
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.textContent = '×';
      rm.setAttribute('aria-label', `Remove ${id}`);
      rm.addEventListener('click', () => {
        wired = wired.filter((x) => x !== id);
        render();
      });
      item.append(span, rm);
      listEl.appendChild(item);
    });
  }
  countEl.textContent = String(wired.length);
  const totalMs = wired.reduce((acc, id) => acc + (NODES.find((x) => x.id === id)?.ms || 0), 0);
  msEl.textContent = `${totalMs.toFixed(2)} ms`;
  shaEl.textContent = await computeChainSha(wired);
}

function render() {
  const s = UI[lang];
  document.documentElement.lang = lang === 'ko' ? 'ko' : 'en';
  btnLang.textContent = lang === 'ko' ? 'KR' : 'EN';
  searchEl.placeholder = s.searchPh;
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const k = el.getAttribute('data-i18n');
    if (s[k]) el.textContent = s[k];
  });

  catEl.innerHTML = '';
  CATEGORIES.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'util-btn' + (activeCat === c ? ' active' : '');
    b.textContent = c === 'All' ? s.allCat : c;
    b.addEventListener('click', () => { activeCat = c; render(); });
    catEl.appendChild(b);
  });

  const q = query.trim().toLowerCase();
  const filtered = NODES.filter((n) => {
    if (activeCat !== 'All' && n.cat !== activeCat) return false;
    if (!q) return true;
    return `${n.id} ${n.cat} ${n.sha} ${n.desc.en} ${n.desc.ko}`.toLowerCase().includes(q);
  });

  gridEl.innerHTML = '';
  filtered.forEach((n) => {
    const isWired = wired.includes(n.id);
    const card = document.createElement('article');
    card.className = 'card node-card' + (isWired ? ' connected' : '');

    const top = document.createElement('div');
    top.className = 'node-top';
    const idEl = document.createElement('div');
    idEl.className = 'node-id';
    idEl.textContent = n.id;
    const catBadge = document.createElement('span');
    catBadge.className = 'badge';
    catBadge.textContent = n.cat;
    top.append(idEl, catBadge);

    const desc = document.createElement('p');
    desc.className = 'node-desc';
    desc.textContent = n.desc[lang];

    const meta = document.createElement('div');
    meta.className = 'node-meta';
    const sha = document.createElement('span');
    sha.className = 'sha-pill';
    sha.textContent = `SHA ${n.sha}…`;
    const lat = document.createElement('span');
    lat.className = 'badge gold';
    lat.textContent = `${n.ms.toFixed(2)}ms · ${n.parity}`;
    meta.append(sha, lat);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = isWired ? 'btn active' : 'btn btn-primary';
    btn.textContent = isWired ? s.connected : s.connect;
    btn.addEventListener('click', () => {
      if (wired.includes(n.id)) wired = wired.filter((x) => x !== n.id);
      else wired = [...wired, n.id];
      render();
    });

    card.append(top, desc, meta, btn);
    gridEl.appendChild(card);
  });

  renderTray();
}

btnLang.addEventListener('click', () => {
  lang = lang === 'en' ? 'ko' : 'en';
  localStorage.setItem('nol_lang', lang);
  render();
});
btnContrast.addEventListener('click', () => {
  applyContrast(document.documentElement.getAttribute('data-contrast') !== 'high');
});
searchEl.addEventListener('input', (e) => { query = e.target.value; render(); });
clearBtn.addEventListener('click', () => { wired = []; render(); });

applyContrast(localStorage.getItem('nol_contrast') === 'high');
render();
