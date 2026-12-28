const UI_STRINGS = {
  en: {
    searchLabel: 'LIVE DOCS SEARCH',
    searchPlaceholder: 'Search CLI, MCP, P-256, SHA, Rust...',
    eyebrow: 'INTERACTIVE DOCUMENTATION PORTAL',
    title: 'NOL-EATER Technical Guide',
    lead: '5-minute Quickstart, CLI Reference, MCP Stdio Integration, 4-Language Deterministic Architecture, and Security Boundary — verified against v2.0-rc receipts with 0 external CDNs.',
    footer: 'NOL-EATER v2.0-rc · Deterministic Execution Graph · Zero runtime LLM calls · ',
    copy: 'Copy',
    copied: 'Copied!',
    matches: (n, total) => `${n} / ${total} sections matching`,
    noMatch: 'No matching documentation sections. Try "init", "mcp", "rust", or "P-256".',
  },
  ko: {
    searchLabel: '실시간 문서 검색',
    searchPlaceholder: 'CLI, MCP, P-256, SHA, Rust 검색...',
    eyebrow: '인터랙티브 문서 포털',
    title: 'NOL-EATER 기술 가이드',
    lead: '5분 퀵스타트, CLI 레퍼런스, MCP Stdio 연동, 4언어 결정론 아키텍처, 보안 경계 — v2.0-rc 실측 영수증 기반·외부 CDN 0.',
    footer: 'NOL-EATER v2.0-rc · 결정론 실행 그래프 · 런타임 LLM 호출 0 · ',
    copy: '복사',
    copied: '복사됨!',
    matches: (n, total) => `${total}개 중 ${n}개 섹션 일치`,
    noMatch: '일치하는 문서 섹션이 없습니다. "init", "mcp", "rust", "P-256" 등으로 검색해 보세요.',
  },
};

const DOC_SECTIONS = [
  {
    id: 'quickstart',
    badge: '5 MIN',
    title: { en: '1. 5-Minute Quickstart', ko: '1. 5분 퀵스타트' },
    keywords: 'quickstart install init lock run bench pyz python node',
    body: {
      en: 'NOL-EATER indexes approved local directories into content-addressed SHA-256 nodes without executing repository code. Use Python 3.13 (or Node 24 for the JS backend) with zero npm/pip installs required for the offline archive.',
      ko: 'NOL-EATER는 승인된 로컬 디렉터리의 파일을 코드 실행 없이 콘텐츠 주소 SHA-256 노드로 인덱싱합니다. 오프라인 아카이브는 Python 3.13(JS 백엔드는 Node 24)만으로 npm/pip 설치 없이 바로 실행됩니다.',
    },
    code: [
      {
        label: '30-Second Quickstart (Public CLI: nol.py / nol.mjs)',
        text: `git clone https://github.com/wwwjangwoncom/nol-eater.git && cd nol-eater\npython nol.py list\npython nol.py run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'\nnode nol.mjs run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'\n# Expected SHA-256 (both Python & JS): 73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049`,
      },
      {
        label: 'V2 Offline Archive (nol.pyz) · Directory Indexing',
        text: `python nol.pyz init C:\\work\\example\npython nol.pyz lock C:\\work\\example\npython nol.pyz run C:\\work\\example\npython nol.pyz bench C:\\work\\example`,
      },
    ],
    notes: {
      en: 'Measured 1-file warm reuse: Python 0.94ms (vs 4.73ms cold), Rust 1.07ms (vs 16.88ms), C++ 1.09ms (vs 19.30ms), JS 2.29ms (vs 81.02ms) — identical SHA f6e414d5… across all 4 runtimes.',
      ko: '실측 1파일 warm 재사용: Python 0.94ms(cold 4.73ms), Rust 1.07ms(16.88ms), C++ 1.09ms(19.30ms), JS 2.29ms(81.02ms) — 4개 런타임 모두 동일 SHA f6e414d5… 출력.',
    },
  },
  {
    id: 'cli-reference',
    badge: 'CLI v2.0',
    title: { en: '2. CLI Reference', ko: '2. CLI 레퍼런스' },
    keywords: 'cli reference init lock run bench graph trace_localize sign install connect execute disconnect guard gate',
    body: {
      en: 'All commands exchange compact UTF-8 JSON over stdin/stdout (trailing LF). Invalid input fails closed with exit code 2. Switch execution kernel via NOL_BACKEND=python|js|rust|cpp.',
      ko: '모든 명령은 stdin/stdout으로 UTF-8 컴팩트 JSON(LF 종료)을 주고받습니다. 잘못된 입력은 종료 코드 2로 fail-closed 처리됩니다. NOL_BACKEND=python|js|rust|cpp 환경변수로 커널을 전환할 수 있습니다.',
    },
    table: {
      headers: { en: ['Command', 'Purpose', 'Exit / Guarantee'], ko: ['명령어', '역할', '종료 / 보장'] },
      rows: [
        ['init <dir>', 'Index regular files as SHA-256 nodes (skips .git, .env*, keys)', 'Read-only scan; never executes repo code'],
        ['lock <dir>', 'Freeze manifest & dependency fingerprints under .nol-v2/', 'Detects any upstream byte drift'],
        ['run <dir>', 'Verify snapshot and execute deterministic graph', '0 runtime LLM calls; atomic state commit'],
        ['graph run [1..16]', 'Run topological DAG layers with worker pool', 'First fault triggers rollback to last good state'],
        ['gate <node_id>', 'Run T15/T16 QA & visual gates from stdin JSON', 'Zero overlaps/clipping/CDN enforcement'],
        ['sign / install / connect', 'ECDSA P-256 signed data-only pack lifecycle', 'Pinned public key; redirects blocked'],
      ],
    },
    code: [
      {
        label: 'Switch Backend Kernel (4-Language Parity)',
        text: `NOL_BACKEND=rust python nol_v2.py graph run 4 < graph.json\nNOL_BACKEND=cpp  python nol_v2.py graph run 4 < graph.json\nNOL_BACKEND=js   python nol_v2.py graph run 4 < graph.json`,
      },
    ],
  },
  {
    id: 'mcp-integration',
    badge: 'MCP STDIO',
    title: { en: '3. MCP Stdio Integration', ko: '3. MCP Stdio 연동' },
    keywords: 'mcp stdio claude cursor codex nol_sha nol_run server config cache readonly',
    body: {
      en: 'Expose NOL-EATER as a read-only Model Context Protocol (MCP) stdio server. Agents call nol_sha and nol_run with an in-memory 256-entry cache — no filesystem writes, remote fetches, or graph mutations are exposed over MCP.',
      ko: 'NOL-EATER를 읽기 전용 MCP(Model Context Protocol) stdio 서버로 연결합니다. 에이전트는 256엔트리 메모리 캐시가 적용된 nol_sha·nol_run 도구를 호출하며, 파일 쓰기나 원격 네트워크 호출 권한은 노출되지 않습니다.',
    },
    code: [
      {
        label: 'JSON Host Config (Claude Desktop / Cursor / IDE)',
        text: `{\n  "mcpServers": {\n    "nol": {\n      "command": "python",\n      "args": ["C:/tools/nol.pyz", "mcp", "serve"]\n    }\n  }\n}`,
      },
      {
        label: 'Codex CLI Registration',
        text: `codex mcp add nol -- python C:/tools/nol.pyz mcp serve`,
      },
    ],
    notes: {
      en: 'Verified directly over stdio (initialize, tools/list, tools/call, cache hit, tamper rejection). Individual third-party IDE host connections are verified separately.',
      ko: 'stdio 프로토콜(initialize, tools/list, tools/call, 캐시 적중, 변조 거부)을 직접 검증했습니다. 개별 서드파티 편집기 연동은 별도 확인 대상입니다.',
    },
  },
  {
    id: 'architecture',
    badge: '4 LANGUAGES',
    title: { en: '4. 4-Language Deterministic Architecture', ko: '4. 4언어 결정론 아키텍처' },
    keywords: 'architecture python js rust cpp parity sha-256 dag incremental 99.8% reuse trace_localize',
    body: {
      en: 'A single common host handles file I/O, topological scheduling, and rollback; four independent kernels (Python, Node.js, Rust, C++) execute identical pure reductions verified across 5,000 fuzz seeds and 72/72 parity checks.',
      ko: '공통 호스트가 파일 I/O·위상 정렬·롤백을 담당하고, 4개의 독립 커널(Python, Node.js, Rust, C++)이 순수 결정론 축약을 수행합니다. 5,000건 퍼징(시드 120015)과 72/72 SHA 일치로 바이트 동일성을 검증했습니다.',
    },
    cards: [
      { name: 'Python 3.13 Kernel', desc: 'Reference host & kernel (v2/core.py). Warm 1K-node DAG p50: 171.39ms.' },
      { name: 'Rust Release Kernel', desc: 'Zero-GC native binary (v2/core.rs). Warm 1K-node DAG p50: 217.95ms.' },
      { name: 'C++ Native Kernel', desc: 'MSVC x64 / nlohmann_json (v2/core.cpp). Warm 1K-node DAG p50: 265.20ms.' },
      { name: 'Node.js 24 Kernel', desc: 'JS runtime parity kernel (v2/core.cjs). Warm 1K-node DAG p50: 403.48ms.' },
    ],
    notes: {
      en: 'Incremental Graph Reuse: mutating 1 root node in a 1,000-node / 10,000-edge DAG re-executes only 2 nodes (root + direct child), reusing 998/1,000 nodes (99.8% reuse) across all 4 backends.',
      ko: '증분 그래프 재사용: 1,000노드·10,000엣지 DAG에서 루트 1개 변경 시 루트+직접 자식 2개만 재실행하고 998/1,000개(99.8%)를 4개 백엔드 모두에서 재사용합니다.',
    },
  },
  {
    id: 'security',
    badge: 'SECURITY',
    title: { en: '5. Security Model & Trust Boundary', ko: '5. 보안 모델 및 신뢰 경계' },
    keywords: 'security p-256 ecdsa signed packs csp sandbox guard path traversal hardlink rollback',
    body: {
      en: 'NOL-EATER enforces strict application-level boundaries: declarative data-only nodes (join/sha/check), ECDSA P-256 pack signing with pinned public keys, and fail-closed validation against 20/20 adversarial inputs (path traversal, hardlinks, corrupt ledgers, orphan refs, arbitrary commands).',
      ko: 'NOL-EATER는 선언형 데이터 전용 노드(join/sha/check), 고정 공개키 기반 ECDSA P-256 서명 팩, 그리고 경로 탈출·하드링크·손상 원장·고아 참조·임의 명령 등 20/20 공격 입력 거부를 애플리케이션 경계에서 강제합니다.',
    },
    code: [
      {
        label: 'Signed Data-Only Pack Workflow (ECDSA P-256)',
        text: `python nol.pyz sign manifest.json < private.pem > signed.json\npython nol.pyz install signed.json PUBLIC_HEX\npython nol.pyz connect demo DIGEST PUBLIC_HEX\npython nol.pyz execute demo PUBLIC_HEX\npython nol.pyz disconnect demo`,
      },
    ],
    notes: {
      en: 'Explicit Non-Claims: This is application-level validation, not a hostile-process OS sandbox. A local user with host/binary modification privileges is outside the trust boundary. Static docs enforce strict CSP (default-src \'none\') with 0 external CDNs.',
      ko: '명시적 한계: 이 모델은 애플리케이션 수준 검증이며 적대적 프로세스에 대한 OS 전체 샌드박스가 아닙니다. 호스트·바이너리를 직접 변조할 수 있는 로컬 권한자는 신뢰 경계 밖입니다. 정적 문서는 엄격 CSP(default-src \'none\')와 외부 CDN 0건을 강제합니다.',
    },
  },
];

let lang = localStorage.getItem('nol_lang') === 'ko' ? 'ko' : 'en';
let query = '';

const btnLang = document.getElementById('btnLang');
const btnContrast = document.getElementById('btnContrast');
const searchInput = document.getElementById('guideSearch');
const searchMeta = document.getElementById('searchMeta');
const tocEl = document.getElementById('guideToc');
const sectionsEl = document.getElementById('guideSections');

function applyContrast(high) {
  if (high) document.documentElement.setAttribute('data-contrast', 'high');
  else document.documentElement.removeAttribute('data-contrast');
  btnContrast.classList.toggle('active', high);
  localStorage.setItem('nol_contrast', high ? 'high' : 'normal');
}

function copyText(text, btn) {
  const done = () => {
    btn.textContent = UI_STRINGS[lang].copied;
    setTimeout(() => { btn.textContent = UI_STRINGS[lang].copy; }, 1200);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(done);
  } else {
    done();
  }
}

function render() {
  const s = UI_STRINGS[lang];
  document.documentElement.lang = lang === 'ko' ? 'ko' : 'en';
  btnLang.textContent = lang === 'ko' ? 'KR' : 'EN';
  searchInput.placeholder = s.searchPlaceholder;
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const k = el.getAttribute('data-i18n');
    if (typeof s[k] === 'string') el.textContent = s[k];
  });

  const q = query.trim().toLowerCase();
  const filtered = DOC_SECTIONS.filter((sec) => {
    if (!q) return true;
    const hay = [
      sec.title.en, sec.title.ko, sec.keywords, sec.body.en, sec.body.ko,
      sec.notes?.en || '', sec.notes?.ko || '',
      ...(sec.code || []).map((c) => c.label + ' ' + c.text),
    ].join(' ').toLowerCase();
    return hay.includes(q);
  });

  searchMeta.textContent = q ? s.matches(filtered.length, DOC_SECTIONS.length) : `${DOC_SECTIONS.length} sections ready`;

  tocEl.innerHTML = '';
  DOC_SECTIONS.forEach((sec) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'toc-btn' + (filtered.some((f) => f.id === sec.id) ? '' : ' muted');
    b.textContent = sec.title[lang];
    b.addEventListener('click', () => {
      if (!filtered.some((f) => f.id === sec.id)) {
        query = '';
        searchInput.value = '';
        render();
      }
      const target = document.getElementById(sec.id);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    tocEl.appendChild(b);
  });

  sectionsEl.innerHTML = '';
  if (!filtered.length) {
    const empty = document.createElement('div');
    empty.className = 'card empty-state';
    empty.textContent = s.noMatch;
    sectionsEl.appendChild(empty);
    return;
  }

  filtered.forEach((sec) => {
    const art = document.createElement('article');
    art.className = 'card doc-section';
    art.id = sec.id;

    const h2 = document.createElement('h2');
    const bdg = document.createElement('span');
    bdg.className = 'badge';
    bdg.textContent = sec.badge;
    h2.appendChild(document.createTextNode(sec.title[lang] + ' '));
    h2.appendChild(bdg);
    art.appendChild(h2);

    const p = document.createElement('p');
    p.className = 'doc-body';
    p.textContent = sec.body[lang];
    art.appendChild(p);

    if (sec.table) {
      const tbl = document.createElement('table');
      tbl.className = 'ref-table';
      const thead = document.createElement('thead');
      const tr = document.createElement('tr');
      sec.table.headers[lang].forEach((h) => {
        const th = document.createElement('th');
        th.textContent = h;
        tr.appendChild(th);
      });
      thead.appendChild(tr);
      tbl.appendChild(thead);
      const tbody = document.createElement('tbody');
      sec.table.rows.forEach((r) => {
        const row = document.createElement('tr');
        r.forEach((cell, idx) => {
          const td = document.createElement('td');
          if (idx === 0) {
            const c = document.createElement('code');
            c.textContent = cell;
            td.appendChild(c);
          } else {
            td.textContent = cell;
          }
          row.appendChild(td);
        });
        tbody.appendChild(row);
      });
      tbl.appendChild(tbody);
      art.appendChild(tbl);
    }

    if (sec.cards) {
      const grid = document.createElement('div');
      grid.className = 'arch-grid';
      sec.cards.forEach((c) => {
        const d = document.createElement('div');
        d.className = 'arch-card';
        const st = document.createElement('strong');
        st.textContent = c.name;
        const cp = document.createElement('p');
        cp.textContent = c.desc;
        d.append(st, cp);
        grid.appendChild(d);
      });
      art.appendChild(grid);
    }

    (sec.code || []).forEach((blk) => {
      const wrap = document.createElement('div');
      wrap.className = 'code-wrap';
      const bar = document.createElement('div');
      bar.className = 'code-bar';
      const lbl = document.createElement('span');
      lbl.textContent = blk.label;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'copy-btn';
      btn.textContent = s.copy;
      btn.addEventListener('click', () => copyText(blk.text, btn));
      bar.append(lbl, btn);
      const pre = document.createElement('pre');
      pre.textContent = blk.text;
      wrap.append(bar, pre);
      art.appendChild(wrap);
    });

    if (sec.notes) {
      const note = document.createElement('p');
      note.className = 'doc-body';
      note.textContent = sec.notes[lang];
      art.appendChild(note);
    }

    sectionsEl.appendChild(art);
  });
}

btnLang.addEventListener('click', () => {
  lang = lang === 'en' ? 'ko' : 'en';
  localStorage.setItem('nol_lang', lang);
  render();
});

btnContrast.addEventListener('click', () => {
  const high = document.documentElement.getAttribute('data-contrast') !== 'high';
  applyContrast(high);
});

searchInput.addEventListener('input', (e) => {
  query = e.target.value;
  render();
});

applyContrast(localStorage.getItem('nol_contrast') === 'high');
render();
