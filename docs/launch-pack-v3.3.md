# NOL-EATER V3.3 런치 팩 (사람 작성용 사실 브리프)

> **이 문서는 내부 조율 참고용입니다. 게시용 문장이 아닙니다.** 생성된 텍스트를 사람 전용 커뮤니티에 복사·붙여넣기 하지 않습니다. 게시 글은 사람 작성자가 아래 "사실"만 보고 직접 씁니다. 이 문서 작성 과정에서 실제 게시·발송·계정 설정 변경은 없었습니다.
> 규칙 확인일: 2026-12-30. 규칙은 수시로 바뀌므로 게시 직전에 원문을 다시 확인합니다.

## 0. 상태 요약

| 항목 | 상태 |
|---|---|
| V3.2 공개 기준 문서 (main `94d3d51`; 원 실측 소스 별도) | 실측값 있음 (아래 §1) |
| V3.3 | Local synthetic I/O and native experiment measured; final three-OS CI/PR status must be checked. No release or universal speed claim. |
| 최종 루트 통합 | V3.3 실측 결과가 나온 뒤 사람이 통합 |
| 실제 게시 | 없음. 채널별 자격 확인 후 사람이 결정 |

## 1. V3.2 기준선 (실측, 합성 로컬 p50) — V3.3과 분리 표기

출처: `docs/benchmarks/v32/README.md`, `README.md`. 고정 분모, 로컬 직렬 실행. 범용 속도 향상 주장 아님.

| 동일 경계 합성 작업 | N × 반복 | 이전 p50 | 이후 p50 |
|---|---:|---:|---:|
| Deep DAG plan + init | 5,000 × 5 | 1184.22 ms | 7.46 ms |
| Warm leaf-only 재실행 | 10,000 × 25 | 1.04 ms | 0.0065 ms |
| 검증 batch (per-row → batch pin audit) | 1,000 × 5 | 517.13 ms | 29.95 ms |

- 같은 픽스처에서 검증된 Python batch는 **26.73 ms**로 Rust 네이티브보다 빠름. "Rust가 더 빠르다"는 주장 금지.
- 트레이드오프(문서에 있음): wide graph 초기 plan 7.83 → 10.54 ms, 첫 dirty index 1.06 → 3.62 ms 등. 함께 공개.
- 증거 파일: `docs/benchmarks/v32/serial-measurements.json` (문서 기재 SHA-256 `20679c4c7b9927651415d79e2dbffba7f959097a23d6456223d500260ff443e9`), 이 문서 작성 시 `Get-FileHash -Algorithm SHA256`으로 일치 확인.
- **주의:** 원 실측 소스는 `4fb4a9719b139ceb0ca92d8bde72d5e700eda9f3`. `git diff 4fb4a97 94d3d51 -- nol.py tools/patec_v32_batch_bench.py` 결과 두 파일 모두 변경됨(138 삽입·16 삭제). 따라서 이 수치를 main 94d3d51에서 재실측한 것으로 표현하지 않음.
- 이 수치는 **합성 로컬 벤치**이며 로컬 LLM 속도 측정이 아님. r/LocalLLaMA에서 LLM 속도처럼 표현 금지.

## V3.3 local proof (2026-12-30, verified Windows synthetic fixture; hosted final CI pending)

- I/O: 8 injected cases isolated, 7 corrected-original recoveries, 1 ambiguous transaction intentionally UNKNOWN/HOLD, one actual effect, 0 silent corruption observed, 0 runtime LLM calls. Full proof 1.030 s on the measured machine after dependencies installed. Reproduce: `python -B tools/v33_io_probe.py`.
- Discovery: 10,000 generated graph nodes, 100 exact ID lookups x 10 rounds; median indexed 0.055950 ms vs linear 21.019950 ms. Not a semantic search, external API or universal performance benchmark.
- Native experiment: N=1,000 x 30 per arm, median baseline Python 47.0161 ms vs Rust 51.6558 ms; experimental Python 46.9997 ms vs Rust 47.6004 ms. Rust improved but remains slower than Python (0.6007 ms), so the experimental change is NOT shipped. The older V3.2 26.73/29.95 ms are different historical runs.
- Candidate branch: https://github.com/wwwjangwoncom/nol-eater/tree/feat/v3.3-hardening ; actual fixture receipt: [JSON](../reports/v33-io.json), result SHA-256 `e53c1de08b09fd96eb3ab0ce8bd383698ae5edae60b0a9077c568cdfd8f35980`. Native raw samples: [JSON](../reports/v33-native.json). Candidate final CI/PR exact SHA must be read from the live PR before publication; no claim of release or deployment.

## 2. 공개 링크 (사용자 제공)

- 공개 저장소: https://github.com/wwwjangwoncom/nol-eater
- 라이브 데모: https://wwwjangwoncom.github.io/nol-eater/demo/ (**게시된 버전이 V3.3 후보와 다를 수 있음**)
- Candidate branch (public but not merged): https://github.com/wwwjangwoncom/nol-eater/tree/feat/v3.3-hardening

## 3. 게시 전 공통 게이트 (모두 통과해야 함)

각 항목은 실제 값으로 채운 뒤에만 체크합니다. 빈칸이면 HOLD.

- [ ] **실측 영수증:** V3.3 실제 측정 파일 경로 = `________` (존재 확인, 없으면 HOLD)
- [ ] **해시:** 영수증 SHA-256 = `________` (직접 계산한 값)
- [ ] **정확한 커밋:** 게시 대상 커밋 SHA 40자 = `________` (push 완료·원격에서 열람 확인)
- [ ] **재현 명령:** 새 클론에서 사람이 직접 실행해 성공 확인한 명령 = `________` (README 기준: `python -B nol.py run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'`는 V3.2 후보 기준이므로 V3.3에서 재확인)
- [ ] **3개 OS CI:** Windows / macOS / Linux 모두 통과한 실제 실행 URL = `________` (하나라도 실패·미실행이면 HOLD)
- [ ] **한계 공개:** 합성 벤치, 로컬 직렬, 고정 분모, 트레이드오프, 레거시 게이트 HOLD(비공개 ref 부재 시), 프로덕션 배포 주장 아님
- [ ] 비공개 데이터·토큰·개인 경로가 문서/링크/스크린샷에 없음
- [ ] 작성자 본인 소속 공개 + AI 보조 사용 사실 공개 (채널 규칙이 요구하는 방식으로)

## 4. 채널별 준비 (자격이 있을 때만; 실제 게시 없음)

공통: 사람이 직접 쓰고, 직접 답글을 답니다. 투표·댓글 요청 금지, 지인 동원 금지, 가짜 계정·정체성 연출 금지.

### 4-1. r/LocalLLaMA — 조건부

- 규칙 근거: https://old.reddit.com/r/LocalLLaMA/about/rules/ (규칙 3·4), https://www.reddit.com/r/LocalLLaMA/comments/1su3ao4/rlocalllama_rule_updates/ (공식 모드 업데이트)
- 요지: 사람이 주도한 글과 코드가 필요. 전부 또는 주로 LLM이 생성한 글이나 코드는 허용하지 않음. 비영어권 작성자의 자기 글 번역·다듬기는 AI 사용 투명 공개 조건으로 예외. 현재 자격/카르마 규칙 충족, 자기홍보 10% 이하 및 관계 공개. 로컬 모델 관련성 필수. AI 기반 개발이 상당 부분 포함된 프로젝트는 규칙 적합성이 불명확하면 글을 올리지 않음.
- **자격 점검:** [ ] 프로젝트가 LLM 생성 코드 제한에 저촉되지 않는지 확인(불명확 시 HOLD; 필요하면 사람 작성자가 모더레이터에게 정확한 제작 경위를 설명하고 허용 여부 확인) [ ] 계정 자격·카르마 충족 [ ] 최근 활동 중 자기홍보 비율 10% 이하 [ ] 규칙 원문 재확인
- **관련성 판정:** NOL-EATER가 로컬 모델 워크플로와 실제로 맞닿는 지점이 있는가? 없으면 **게시하지 않음**. 합성 DAG 벤치만으로는 관련성이 약함.
- 작성 체크리스트(사람이):
  - [ ] 각도: 로컬 모델 사용자가 겪는 재실행·검증 비용 중 어느 부분을 다루는지 본인 경험으로 한 가지
  - [ ] 문제: 구체적 상황 1개 (본인이 겪은 것)
  - [ ] 테스트 연관성: 로컬 모델과 연결되는 실제 측정이 있는가 (없으면 "측정 없음"이라고 명시)
  - [ ] 소속 공개, AI 보조 공개, 한계 공개
- 사실 브리프: §1 수치는 로컬 LLM 속도가 아님 / V3.3 수치는 §3 통과 후에만.
- 사람 한 줄 행동 (자격 충족 시에만): 위 체크리스트를 본인 말로 채워 초안을 직접 쓰고, 모드 규칙과 대조한 뒤 직접 게시 여부를 결정한다.

### 4-2. r/Python — 단독 쇼케이스 **BLOCK**

- 규칙 근거: https://www.reddit.com/r/Python/wiki/rules/ — 규칙 1은 단독 쇼케이스 글을 금지하며, 멀티 AI/API 래퍼 글도 포함. 허용 경로는 월간 쇼케이스 스레드 또는 일간 스레드뿐.
- **1월 3일 Showoff Sunday 단독 글: BLOCK.** 일정에 넣지 않음.
- 허용 경로(월간/일간 스레드)로 갈 경우 영어 섹션 구조 필요: *What My Project Does / Target Audience / Comparison* — 사람이 직접 영어로 작성. 무료 소스 공개와 실제 Python 관련성 필요.
- 점검: [ ] 해당 스레드가 현재 열려 있고 규칙이 그대로인지 [ ] 단독 글 아님 [ ] 라이선스 MIT 공개 확인
- 작성 체크리스트: 각도(Python 개발자에게 의미 있는 부분: 순수 Python CLI 실행, 검증 batch) / 문제 1개 / 비교 대상은 사실만(경쟁 도구 비방 금지) / 재현 명령 / 한계.
- 사람 한 줄 행동 (스레드 자격 충족 시에만): 열려 있는 스레드를 확인하고, 세 섹션을 직접 영어로 써서 해당 스레드 안에만 올린다.

### 4-3. GeekNews — 조건부

- 규칙 근거: https://news.hada.io/blog/show , https://news.hada.io/guidelines — 실제 사용 가능한 작업물, 한국어, 제목은 "프로젝트명 + 핵심 기능", 메이커 본인이 작성·응답, 제한 기간 내 동일 프로젝트 재게시 불가(메이저 버전이어도 동일), YouTube 링크 금지, 투표 요청 금지.
- **1월 3일 09:00 KST는 잠정안.** 규칙과 계정 상태가 허용할 때만 유지, 아니면 폐기.
- **자격 점검:** [ ] 과거 동일 프로젝트 게시 이력과 제한 기간 확인 (제한 기간 이내이면 V3.3이어도 **게시 불가**) [ ] 계정 상태 [ ] 본문에 YouTube 링크 없음 (README의 60초 영상은 파일이며, 링크 방식 확인) [ ] 가이드라인 재확인
- 작성 체크리스트(사람이): 각도 1개 / 해결하는 문제 1개 (본인 사례) / 직접 돌려볼 수 있는 방법 / 측정은 §1·§3 범위만 / 한계 / 댓글에 본인이 직접 응답할 시간 확보.
- 사람 한 줄 행동 (자격 충족 시에만): 제한 기간과 계정 상태를 확인한 뒤, 한국어 제목(프로젝트명 + 핵심 기능)과 설명을 직접 써서 직접 제출한다.

## 5. 게시 금지·보류 채널

### Hacker News — 게시 보류
- 근거: https://news.ycombinator.com/newsguidelines.html , https://news.ycombinator.com/newsfaq.html — AI 생성/편집 텍스트 및 자동 게시 금지, 삭제 후 재게시 금지.
- 죽은(dead) 글은 해당 게시물 상태가 복구되기 전 재게시하지 않음. 개별 게시물 상태는 게시자가 확인.
- 가능한 경로: 사람이 직접 게시 ID를 모아 hn@ycombinator.com에 재검토를 요청할 수 있음. **이 문서 작업에서 발송하지 않음.** 요청문도 사람이 직접 작성. 삭제·재게시·우회 금지.

### LinkedIn — 계정 복구만
- 근거: https://www.linkedin.com/help/linkedin/answer/a1340522/account-restrictions?lang=en , https://www.linkedin.com/help/linkedin/answer/a1342692?lang=en
- 공식 로그인 상태 안내와 신원 확인 절차로만 복구. 우회·대체 계정·제3자 대행 금지. 복구 전에는 게시 계획 없음.

## 6. 하지 않는 것

실제 게시, 투표/댓글 요청, 지인 동원, 정체성 연출, 계정 설정 변경, 외부 발송, 유료 홍보, 자동화 게시, V3.3 수치 추정 및 임의의 영수증 경로·해시 기재.

## 7. V3.3 통합 시 할 일 (사람)

1. V3.3 실측 완료 → §3 게이트 빈칸을 실제 값으로 채움.
2. §1과 별도 섹션으로 V3.3 결과 추가 (기준선과 섞지 않음).
3. 3개 OS CI 통과 URL, push된 커밋 SHA, 재현 명령 성공 기록 확인.
4. 채널별 자격 재확인 후 해당 채널만 사람이 직접 진행.
