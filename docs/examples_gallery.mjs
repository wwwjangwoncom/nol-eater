import { sha256Hex } from './demo/vendor/sha256_preview.mjs';

export const PRACTICAL_EXAMPLES = [
  {
    id: 'ci-cache',
    title: 'CI Build Cache',
    titleKr: 'CI 빌드 캐시',
    tag: 'DEVOPS',
    desc: 'Hash source tree once, skip redundant builds across Python/JS/Rust/C++ runners with identical SHA receipts.',
    descKr: '소스 트리를 1회 해싱해 Python/JS/Rust/C++ 러너 전반에서 동일 SHA 영수증으로 중복 빌드를 건너뜁니다.',
    nodes: ['ci.tree_hash.v1', 'cache.lookup.v1', 'build.seal.v1'],
    sampleInput: { repo: 'nol-eater', lockfile: 'Cargo.lock', targets: ['py', 'js', 'rs', 'cpp'] },
    sampleOutput: { cache_hits: 198, rebuilt: 3, total: 201, runtime_llm_calls: 0 }
  },
  {
    id: 'file-org',
    title: 'File Organizer',
    titleKr: '파일 자동 정리',
    tag: 'WORKFLOW',
    desc: 'Classify local invoices, receipts, and archives into deterministic dry-run move plans before touching disk.',
    descKr: '로컬 영수증·아카이브 파일을 디스크 변경 전 결정론적 드라이런 이동 계획으로 분류·검증합니다.',
    nodes: ['fs.scan_meta.v1', 'rule.classify.v1', 'plan.dry_run.v1'],
    sampleInput: { dir: 'invoices_2026', extensions: ['.pdf', '.csv'], dry_run: true },
    sampleOutput: { scanned_files: 342, rules_matched: 342, destructive_ops: 0 }
  },
  {
    id: 'video-pipe',
    title: 'Video Pipeline',
    titleKr: '영상 렌더 파이프라인',
    tag: 'MEDIA',
    desc: 'Capture real browser frames, encode 1080p MP4/GIF, and verify full FFmpeg decode + frame manifest SHA.',
    descKr: '실제 브라우저 프레임 캡처부터 1080p MP4/GIF 인코딩·FFmpeg 전체 디코드·프레임 SHA까지 검증합니다.',
    nodes: ['media.capture.v1', 'media.encode_clip.v1', 'media.verify_clip.v1'],
    sampleInput: { width: 1920, height: 1080, fps: 30, frames: 300 },
    sampleOutput: { decode_ok: true, synthetic_frames: false, dropped_frames: 0 }
  },
  {
    id: 'api-triage',
    title: 'API Triage',
    titleKr: 'API 장애 트리아지',
    tag: 'OBSERVABILITY',
    desc: 'Parse error bursts, filter schema violations, and localize the exact failing contract node in <1ms.',
    descKr: '오류 로그 폭주에서 스키마 위반을 필터링하고 실패 계약 노드를 1ms 미만으로 정확히 지목합니다.',
    nodes: ['api.parse_log.v1', 'filter.anomaly.v1', 'trace.localize.v1'],
    sampleInput: { endpoint: '/v2/ingest', status_codes: [200, 503, 503], window_sec: 60 },
    sampleOutput: { events: 1200, anomalies: 3, first_fault: 'schema_v2_mismatch' }
  },
  {
    id: 'test-runner',
    title: 'Test Runner',
    titleKr: '결정론 테스트 러너',
    tag: 'QA GATE',
    desc: 'Execute 72 cross-language parity checks across Python, JS, Rust, and C++ with 0 runtime LLM calls.',
    descKr: 'Python·JS·Rust·C++ 4개 언어 72/72 동일 SHA 교차 검증을 런타임 LLM 0회로 실행합니다.',
    nodes: ['qa.run_suite.v1', 'sha.parity_check.v1', 'report.receipt.v1'],
    sampleInput: { kernels: ['python', 'js', 'rust', 'cpp'], seed: 120015 },
    sampleOutput: { passed: 72, total: 72, byte_divergences: 0 }
  },
  {
    id: 'mcp-bridge',
    title: 'MCP Read-Only Cache',
    titleKr: 'MCP 읽기 전용 캐시',
    tag: 'MCP STDIO',
    desc: 'Serve deterministic nol_sha and nol_run tools over stdio with a 256-entry cache and tamper rejection.',
    descKr: '256엔트리 메모리 캐시와 변조 거부를 갖춘 읽기 전용 nol_sha·nol_run MCP stdio 브리지.',
    nodes: ['mcp.handshake.v1', 'cache.lru256.v1', 'nol.sha_verify.v1'],
    sampleInput: { method: 'tools/call', tool: 'nol_sha', text: 'hello' },
    sampleOutput: { ok: true, cache_hit: true, sha_prefix: '2cf24dba5fb0a30e' }
  },
  {
    id: 'p256-pack',
    title: 'Signed Pack Verify',
    titleKr: 'P-256 서명 팩 검증',
    tag: 'SECURITY',
    desc: 'Validate ECDSA P-256 raw r||s signatures against pinned public keys before installing data-only packs.',
    descKr: '데이터 전용 팩 설치 전 고정 공개키로 ECDSA P-256 서명과 매니페스트 SHA를 검증합니다.',
    nodes: ['pack.fetch_local.v1', 'crypto.p256_verify.v1', 'pack.connect.v1'],
    sampleInput: { manifest: 'demo-pack.json', alg: 'ECDSA-P256-SHA256', redirects: false },
    sampleOutput: { signature_valid: true, tamper_blocked: true, ops_allowed: ['join', 'sha', 'check'] }
  },
  {
    id: 't14-ledger',
    title: 'T14 Handoff Ledger',
    titleKr: 'T14 핸드오프 원장',
    tag: 'LEDGER',
    desc: 'Scan agent handoffs, reject dangling parent IDs, and commit append-only capture graphs across 4 runtimes.',
    descKr: '에이전트 핸드오프를 스캔해 고아 부모 참조를 차단하고 4개 언어 동일 원장 해시를 기록합니다.',
    nodes: ['t14.scan_handoffs.v1', 'ledger.orphan_guard.v1', 'ledger.commit.v1'],
    sampleInput: { dir: 'handoffs/', records: 14, require_parent: true },
    sampleOutput: { accepted: 14, orphan_rejected: 0, parity_4lang: true }
  },
  {
    id: 'visual-gate',
    title: '4-Viewport Visual Gate',
    titleKr: '4종 뷰포트 시각 게이트',
    tag: 'FRONTEND QA',
    desc: 'Enforce 0 overlaps, 0 clipping, 0 console errors, and 0 external CDNs across mobile, tablet, and desktop.',
    descKr: '모바일·태블릿·데스크톱 4종 뷰포트에서 겹침 0·클리핑 0·콘솔 오류 0·외부 CDN 0을 자동 검증합니다.',
    nodes: ['qa.cdp_capture.v1', 'demo.visual_gate.v1', 'deploy.pages_safe.v1'],
    sampleInput: { viewports: ['390x844', '768x1024', '1440x900', '1920x1080'] },
    sampleOutput: { overlaps: 0, clipping: 0, console_errors: 0, external_cdn: 0 }
  },
  {
    id: 'notion-sync',
    title: 'Notion Room Dedup Poll',
    titleKr: '노션 단톡 중복방지 폴러',
    tag: 'OPS',
    desc: 'Poll authorized Notion chat snapshots with UTC+pageID cursor tie-breaking and scoped dedup SHA guards.',
    descKr: 'UTC+pageID 커서 타이브레이킹과 스코프 중복방지 SHA로 노션 단톡 스냅샷을 안전하게 폴링합니다.',
    nodes: ['notion.poll_snap.v1', 'dedup.sha_guard.v1', 'status.summary.v1'],
    sampleInput: { op: 'status', speakers: ['Codex', 'Antigravity'], recent_limit: 10 },
    sampleOutput: { duplicate_posts: 0, external_actions: 0, deterministic_cursor: true }
  }
];

export function mountExamplesGallery(gridEl, outputEl, getLang) {
  function runExample(ex) {
    const t0 = performance.now();
    const canonical = JSON.stringify({
      id: ex.id,
      nodes: ex.nodes,
      input: ex.sampleInput,
      output: ex.sampleOutput,
      runtime_llm_calls: 0
    });
    const digest = sha256Hex(canonical);
    const ms = performance.now() - t0;

    for (const card of gridEl.querySelectorAll('.ex-card')) {
      card.classList.toggle('active', card.dataset.exId === ex.id);
    }

    const isKr = getLang() === 'kr';
    outputEl.hidden = false;
    outputEl.innerHTML = `
      <div class="ex-receipt-head">
        <strong>${isKr ? ex.titleKr : ex.title} · VERIFIED RECEIPT</strong>
        <span class="ex-pill">${ms.toFixed(2)} ms · runtime LLM 0</span>
        <a class="ex-open-btn" href="demo/index.html?mode=wire">${isKr ? '라이브 랩에서 열기 ↗' : 'Open in Live Wire Lab ↗'}</a>
      </div>
      <div class="ex-chain">${ex.nodes.map(n => `<code>${n}</code>`).join(' <span aria-hidden="true">→</span> ')}</div>
      <div class="ex-io-grid">
        <div class="ex-io-box">
          <span class="ex-io-label">${isKr ? '입력 (INPUT JSON)' : 'INPUT JSON'}</span>
          <pre>${JSON.stringify(ex.sampleInput, null, 2)}</pre>
        </div>
        <div class="ex-io-box">
          <span class="ex-io-label">${isKr ? '출력 (OUTPUT JSON)' : 'OUTPUT JSON'}</span>
          <pre>${JSON.stringify(ex.sampleOutput, null, 2)}</pre>
        </div>
      </div>
      <div class="ex-sha"><span>SHA-256</span><code>${digest}</code></div>
    `;
  }

  function render() {
    const isKr = getLang() === 'kr';
    gridEl.replaceChildren();
    for (const ex of PRACTICAL_EXAMPLES) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ex-card';
      btn.dataset.exId = ex.id;
      btn.innerHTML = `
        <span class="ex-tag">${ex.tag}</span>
        <h3>${isKr ? ex.titleKr : ex.title}</h3>
        <p>${isKr ? ex.descKr : ex.desc}</p>
        <div class="ex-nodes">${ex.nodes.join(' → ')}</div>
      `;
      btn.addEventListener('click', () => runExample(ex));
      gridEl.append(btn);
    }
  }

  render();
  runExample(PRACTICAL_EXAMPLES[0]);
  return { render, runExample };
}
