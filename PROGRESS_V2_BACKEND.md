# V2 backend

Base b705c2e · feat/v2-mega-engine · local only

공통 호스트가 입출력을 처리하며 네 언어 커널의 결정론적 출력을 비교한다. 테스트는 python tests/v2_verify.py <번호>로 재현한다.

### Phase 1 · 완료

외부 레포 파일별 SHA 노드화, 잠금과 원본 변경 차단, cold/warm 결과 비교. 1파일 시간은 before-after.txt 참조.

코드 6b11771282f341f1989beb2b7f1bc3a0ac6febea · [4/4 검증](verification/v2/phase01.json) · 실패/HOLD 없음

### Phase 2 · 완료

MCP stdio 초기화·조회·실호출·캐시·변조 거부 확인. 각 편집기에서의 연결은 별도 미검증.

코드 82b2912509c5b70d357f255de42523893a290ae4 · [4/4 검증](verification/v2/phase02.json) · 실패/HOLD 없음

### Phase 3 · 완료

4개 커널 의존성 정렬과 실행, 호스트 직렬·병렬 스케줄링, 순환·고아·중복 차단 확인.

코드 175c728600126305a3f3b7256ee3534dddefbd7e · [4/4 검증](verification/v2/phase03.json) · 실패/HOLD 없음

### Phase 4 · 완료

trace_localize는 정렬된 최초 불일치와 실행 오류를 지목한다. 상태를 성공 시에만 교체하고 실패 시 이전 바이트를 유지한다.

코드 1891db2ce53421212383da56958e9cd38af0024f · [4/4 검증](verification/v2/phase04.json) · 실패/HOLD 없음

### Phase 5 · 완료

T14 네 구현을 V2 CLI로 연결. 동일한 스캔·재실행·기록·그래프·상태 응답과 원장 해시 확인.

코드 81417764baa959320ab5010aa4ff521969b77e76 · [4/4 검증](verification/v2/phase05.json) · 실패/HOLD 없음

### Phase 6 · 완료

1,000개 중 루트 1개 및 연결된 자식 1개만 재실행, 99.8% 재사용. 의존성 변경 시 99.9% 재사용. 네 백엔드 확인.

코드 fc38847ff4a7264dc6d97d6aad4e23d68b212672 · [4/4 검증](verification/v2/phase06.json) · 실패/HOLD 없음

### Phase 7 · 완료

T16 네 게이트 13건. Pages는 응답 증거 검증과 선택 GET만 지원하며 배포·푸시하지 않음. 합성 리포트로 검증.

코드 5eb0cddf2565199347a2fcfee4a93fad2b3401d5 · [4/4 검증](verification/v2/phase07.json) · 실패/HOLD 없음

### Phase 8 · 완료

P-256 서명·본문 SHA 검증, 로컬과 루프백 HTTPS 설치 및 연결·실행·분리, 변조 거절 검증. 공개 호스트 미사용.

코드 567dacf4550d7ca032a57d3439d5c14f050eb0c9 · [4/4 검증](verification/v2/phase08.json) · 실패/HOLD 없음

### Phase 9 · 완료

선언형 노드만 허용. 경로·하드링크·깨진 원장·고아·임의 명령 시험 20건 모두 거절. OS 전체 격리 및 모든 공격에 대한 보장은 아님.

코드 7cce410f927fb249dd2cf3626191b66be6442977 · [4/4 검증](verification/v2/phase09.json) · 실패/HOLD 없음

### Phase 10 · 완료

Windows x64 Python 3.13 단일 pyz 및 JS 번들, Rust·C++ 릴리스 내장. 격리 폴더에서 네 경로 DAG와 T14 실행 확인. Node 번들 호스트는 Python 필요.

코드 de603ed5b6eba2cfbc00e0612408e8c0e75853f1 · [4/4 검증](verification/v2/phase10.json) · 실패/HOLD 없음

### Phase 11 · 완료

1,000노드·10,000엣지 두 계층 DAG. 각 언어 cold/warm 30쌍, 프로세스 기동 포함. 전체 원자료와 통계 bench.json.

코드 769376bdb034367bf664b13a56bb7d28526cef8a · [4/4 검증](verification/v2/phase11.json) · 실패/HOLD 없음

### Phase 12 · 완료

시드 120015로 5,000건 네 언어 바이트 대조. 깨진 UTF-8·CRLF·Windows 장경로·동시 쓰기 24건 중 고유 5건 보존 확인.

코드 9c97fd52c0c9eab81aa3d226fd0723564a9abe19 · [4/4 검증](verification/v2/phase12.json) · 실패/HOLD 없음

### Phase 13 · 완료

최종 코어·T14·T15·T16 재검증 및 T15 QA 게이트 네 언어 재실행. 벤치마크는 Phase 11의 실측 영수증 사용.

코드 e6aeb46f85bea39adbb0914d5042ab6d654cb9f3 · [4/4 검증](verification/v2/phase13.json) · 실패/HOLD 없음

### Phase 14 · 완료

CLI/API 문서와 격리 예제 5개. CI 캐시·중복 파일 격리·실제 MP4/PNG·루프백 HTTP 503·테스트 프로세스를 네 백엔드로 검증.

코드 da6ddcf21016f957fc2c244c36bd056cd0190319 · [4/4 검증](verification/v2/phase14.json) · 실패/HOLD 없음

### Phase 15 · 완료

코드 572bca65f05fae01573d54e9ba7cf118fcae5de5 · [패키지 4/4 검증](verification/v2/phase15.json) · 기존 회귀 11/11 통과. 오프라인 패키지·MCP 노드 실행·SHA 검사·캐시·예제 재확인.

RC 소스 7855b18ca79cf35968e5ea7ad04ee5296ffe9029 · [비공개 Drive](https://drive.google.com/drive/folders/1trQO7qbqGJRajg5gohNbWa7fbyUyij20) 10/10 재다운로드 SHA-256 일치 · 복원한 487개 파일 대조 및 실행본 검사 통과.
SHA256SUMS.txt SHA-256 19bb6904da4ddd2522f538a312ef6d6b1e84dfd757783a524e00c423b86f2193

[노션 완료 보고](https://www.notion.so/4444169c98f28140b25bf5174b13749a) 화자 Codex, 완료, 상세·링크 재조회 확인. 실패/HOLD 없음.

## 다음

Phase 1–15 종료. 이 체크포인트는 RC 동결 이후의 외부 검증 기록만 추가한다.
보호 경로와 원격 변경 없음. 실제 편집기별 연결, 외부 공개 배포, 실계정 발행은 검증하지 않았다.
