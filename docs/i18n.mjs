export const DICT = {
  en: {
    subhead: '135-NODE RADIAL UNIVERSE · INTERACTIVE DEMO V3',
    btnOverview: '01 · Universe',
    btnModels: '02 · AI Models',
    btnPlugin: '03 · Connect & Run',
    btnAgent: '04 · Agent Domain',
    btnResources: '05 · Resources',
    btnLiveWire: 'Live Wire Lab',
    btnCompare: 'Before vs After',
    btnLod100k: '100K LOD',
    starGithub: 'Star on GitHub',
    eyebrowSpeed: 'MEASURED END-TO-END SPEEDUP',
    eyebrowLang: 'CROSS-LANGUAGE DETERMINISM',
    eyebrowJobs: 'VERIFIED BATCH THROUGHPUT',
    eyebrowInspector: 'RECORDED PROOF INSPECTOR',
    kpiTime: 'Query / Exec Time',
    kpiLlm: 'Runtime LLM',
    kpiCount: 'Visible Members',
    kpiRole: 'Node Role',
    shaLabel: 'RECORDED SHA-256',
    metaLabel: 'VERIFIED METADATA & RECEIPT',
    btnRunWire: 'RUN Pipeline',
    btnInjectBug: 'Inject Bug (trace_localize)',
    btnResetWire: 'Reset Chain',
    btnCopyJson: 'Copy JSON',
    // Landing page strings
    heroEyebrow: 'DETERMINISTIC EXECUTION GRAPH FOR AI AGENTS',
    heroTitle: 'Let AI click once too.',
    heroSub: 'Your agent rewrites the same code every run. NOL-EATER wires it once: 0.40 s, 0 LLM calls, same SHA-256 in Python, JS, Rust & C++.',
    ctaDemo: 'Launch Interactive Demo v3',
    ctaInstallTitle: '1-LINE INSTALL',
    ctaMcpTitle: 'MCP CONFIG (1-BLOCK COPY)',
    btnCopy: 'Copy',
    btnCopied: 'Copied!',
    galleryEyebrow: 'REAL-WORLD PRACTICAL EXAMPLES',
    galleryTitle: '10 Deterministic Pipelines You Can Click & Verify Now',
    gallerySub: 'Click any card to run its deterministic node graph locally and inspect its SHA-256 receipt, or open it directly in the Live Wire Lab.'
  },
  kr: {
    subhead: '135노드 방사형 우주 · 인터랙티브 체험판 V3',
    btnOverview: '01 · 우주 전체',
    btnModels: '02 · AI 모델',
    btnPlugin: '03 · 연결 실행',
    btnAgent: '04 · 에이전트',
    btnResources: '05 · 리소스',
    btnLiveWire: '라이브 연결 랩',
    btnCompare: '전후 비교',
    btnLod100k: '10만 LOD',
    starGithub: 'Star on GitHub',
    eyebrowSpeed: '실측 종단 속도 향상',
    eyebrowLang: '다국어 결정론 일치',
    eyebrowJobs: '검증된 배치 처리량',
    eyebrowInspector: '실측 영수증 인스펙터',
    kpiTime: '조회 / 실행 시간',
    kpiLlm: '런타임 LLM',
    kpiCount: '표시 노드 수',
    kpiRole: '노드 역할',
    shaLabel: '기록된 SHA-256',
    metaLabel: '검증 메타데이터 및 영수증',
    btnRunWire: '파이프라인 실행',
    btnInjectBug: '버그 주입 (trace_localize)',
    btnResetWire: '체인 초기화',
    btnCopyJson: 'JSON 복사',
    // Landing page strings
    heroEyebrow: 'AI 에이전트를 위한 결정론 실행 그래프',
    heroTitle: 'Let AI click once too.',
    heroSub: 'AI에게 매번 같은 파서와 스크립트를 다시 짜게 하지 마세요. 잠금된 결정론 노드를 한 번 연결하면 Python·JS·Rust·C++ 어디서나 동일한 SHA-256으로 런타임 LLM 0회·밀리초 단위로 재사용됩니다.',
    ctaDemo: '인터랙티브 체험판 v3 열기',
    ctaInstallTitle: '1줄 설치 복사',
    ctaMcpTitle: 'MCP 설정 1블록 복사',
    btnCopy: '복사',
    btnCopied: '복사됨!',
    galleryEyebrow: '실무 예제 갤러리',
    galleryTitle: '지금 클릭해 검증할 수 있는 10가지 실무 파이프라인',
    gallerySub: '카드를 클릭하면 결정론 노드 그래프를 브라우저에서 즉시 실행해 SHA-256 영수증을 확인하거나 라이브 연결 랩에서 직접 수정할 수 있습니다.'
  }
};

export function applyI18n(lang) {
  const table = DICT[lang] || DICT.en;
  document.documentElement.lang = lang === 'kr' ? 'ko' : 'en';
  for (const el of document.querySelectorAll('[data-i18n]')) {
    const key = el.getAttribute('data-i18n');
    if (table[key]) el.textContent = table[key];
  }
  return lang;
}
