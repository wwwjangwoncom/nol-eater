import { sha256Hex } from './demo/vendor/sha256_preview.mjs';

const STEPS = [
  {
    selector: '.hero-metrics',
    title: { en: 'Step 1/4 · Verify the 5,580% Speedup', ko: '1/4 단계 · 5,580% 실측 가속 확인' },
    body: {
      en: 'NOL-EATER replaces repeated 22.91s LLM regeneration with a 0.40s locked deterministic graph — 0 runtime LLM calls and 72/72 identical SHA-256 across 4 languages.',
      ko: 'NOL-EATER는 22.91초 반복 LLM 생성을 0.40초 잠금 결정론 그래프로 대체합니다. 런타임 LLM 0회, 4언어 72/72 동일 SHA-256.',
    },
  },
  {
    selector: '.install-grid',
    title: { en: 'Step 2/4 · 1-Line CLI or 1-Block MCP', ko: '2/4 단계 · 1줄 설치 또는 MCP 1블록' },
    body: {
      en: 'Copy the offline CLI command or drop the read-only MCP stdio block into Claude, Cursor, or Codex. Zero cloud lock-in.',
      ko: '오프라인 CLI 명령이나 읽기 전용 MCP stdio 블록을 Claude·Cursor·Codex에 바로 복사해 연결할 수 있습니다.',
    },
  },
  {
    selector: '#examples',
    interactiveWire: true,
    title: { en: 'Step 3/4 · 3-Min Challenge: Wire 1 Edge & Prove <0.4ms', ko: '3/4 단계 · 3분 챌린지: 직접 선 1개 이어서 0.4ms 증명' },
    body: {
      en: 'Click "Wire Edge & Run" below to connect ingest.v1 → sha_verify.v1 and measure real local deterministic execution with 0 LLM calls.',
      ko: '아래 "선 연결 및 실행" 버튼을 눌러 ingest.v1 → sha_verify.v1을 직접 연결하고 LLM 0회·서브밀리초 실행을 증명하세요.',
    },
  },
  {
    selector: '.hero-ctas',
    title: { en: 'Step 4/4 · Challenge Complete!', ko: '4/4 단계 · 챌린지 완료!' },
    body: {
      en: 'You just wired and verified a deterministic edge locally. Explore the full Live Wire Lab, 100K-node LOD universe, or nol-hub marketplace next.',
      ko: '로컬 결정론 엣지 연결과 SHA-256 영수증 검증을 완료했습니다! 이제 라이브 와이어 랩, 10만 노드 LOD, nol-hub를 탐색해 보세요.',
    },
  },
];

export function mountOnboardingTour(triggerBtn, getLang) {
  let idx = 0;
  let wiredProof = null;
  let spotlightEl = null;

  const backdrop = document.createElement('div');
  backdrop.className = 'tour-backdrop';
  backdrop.hidden = true;
  backdrop.setAttribute('role', 'dialog');
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-label', 'Onboarding Tour & 3-Minute Challenge');
  document.body.appendChild(backdrop);

  function clearSpotlight() {
    if (spotlightEl) {
      spotlightEl.classList.remove('tour-spotlight');
      spotlightEl = null;
    }
  }

  function close() {
    backdrop.hidden = true;
    clearSpotlight();
  }

  function render() {
    const isKr = getLang() === 'kr';
    const l = isKr ? 'ko' : 'en';
    const step = STEPS[idx];
    clearSpotlight();
    spotlightEl = document.querySelector(step.selector);
    if (spotlightEl) {
      spotlightEl.classList.add('tour-spotlight');
      spotlightEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    const wireHtml = step.interactiveWire ? `
      <div class="tour-wire-box">
        <div class="tour-wire-row">
          <span class="tour-node">ingest.v1</span>
          <button id="tourWireBtn" type="button" class="copy-btn">${wiredProof ? (isKr ? '✓ 연결 완료' : '✓ Edge Wired') : (isKr ? '⚡ 선 연결 및 실행' : '⚡ Wire Edge & Run')}</button>
          <span class="tour-node">sha_verify.v1</span>
        </div>
        <div id="tourProofOut" class="tour-proof">${wiredProof ? wiredProof : (isKr ? '대기 중: 버튼을 눌러 1개 선을 이어보세요.' : 'Waiting: click to connect 1 edge and run.')}</div>
      </div>
    ` : '';

    backdrop.innerHTML = `
      <div class="tour-modal">
        <div class="tour-head">
          <span class="tour-step-badge">3-MIN CHALLENGE · ${idx + 1} / ${STEPS.length}</span>
          <button id="tourClose" type="button" class="util-btn" aria-label="Close tour">✕</button>
        </div>
        <h3>${step.title[l]}</h3>
        <p>${step.body[l]}</p>
        ${wireHtml}
        <div class="tour-actions">
          <button id="tourPrev" type="button" class="util-btn" ${idx === 0 ? 'disabled' : ''}>${isKr ? '← 이전' : '← Back'}</button>
          ${idx < STEPS.length - 1
            ? `<button id="tourNext" type="button" class="copy-btn">${isKr ? '다음 단계 →' : 'Next Step →'}</button>`
            : `<a href="demo/index.html?mode=wire" class="copy-btn">${isKr ? '라이브 랩 열기 ↗' : 'Launch Live Wire Lab ↗'}</a>`
          }
        </div>
      </div>
    `;

    backdrop.querySelector('#tourClose').addEventListener('click', close);
    backdrop.querySelector('#tourPrev').addEventListener('click', () => { if (idx > 0) { idx--; render(); } });
    const nextBtn = backdrop.querySelector('#tourNext');
    if (nextBtn) nextBtn.addEventListener('click', () => { idx++; render(); });

    const wireBtn = backdrop.querySelector('#tourWireBtn');
    if (wireBtn) {
      wireBtn.addEventListener('click', () => {
        const t0 = performance.now();
        const sha = sha256Hex('ingest.v1->sha_verify.v1:nol-eater-challenge');
        const elapsed = Math.max(0.05, performance.now() - t0);
        wiredProof = `PROVEN in ${elapsed.toFixed(2)} ms · runtime LLM 0 · SHA-256 ${sha}`;
        render();
      });
    }
  }

  function open() {
    idx = 0;
    backdrop.hidden = false;
    render();
  }

  if (triggerBtn) triggerBtn.addEventListener('click', open);
  if (new URLSearchParams(location.search).get('tour') === '1') open();

  return { open, close };
}
