# NOL-EATER 미해결·암묵지 백로그 (2027-01-01)

기준: `a355e8b915415ba6acd40da5164457359ad659d1`. 등록 승인 범위: 백로그 기록만, 구현·푸시·배포하지 않음.
확인된 미해결 범위 14개(OPEN), 추가 검증 가설 10개(UNVERIFIED). 최신 main 전체 회귀를 이 문서 작성 과정에서 새로 실행한 것은 아님.

기존 T14 및 디자인 게이트를 재사용하며 중복 구현하지 않는다. 모든 작업은 1노드 1역할, 슈퍼노드 참조형, 기존 보호 파일 유지, 원본 증거 보존, 실제 외부 모델 사용량 기록을 준수한다.

## 작업 순서
- 1차: B04 기준 회귀, B07 자동 캡처, B01/B02 디자인 게이트, B06/B13 경제성 실증 및 B21 모델 운영.
- 2차: 의존성·상태·보안(B15–18,B22–24) 우선 검증 후 B08/B09 연결, B05/B10/B12/B20 성능, B11 실기기 테스트.
- B03 역사 HOLD와 B14 문서 정합성은 별도 트랙. 사람 승인 또는 자료 없이 완료로 처리하지 않는다.

## 항목
### NOL-B01 · P0 · UI 전체 동적 디자인 게이트
- 상태: OPEN (known_gap)
- 근거/가설: 현재 정적 예제만 strict PASS; 실제 제품 root audit HOLD
- 완료 기준: 실제 제품 경로에서 동적 DOM·상태·키보드·반응형을 독립 실측; 지원 불가 부분 HOLD 유지
- 선행: 없음; 트랙: ui

### NOL-B02 · P0 · 프로젝트 등록 누락 차단
- 상태: OPEN (known_gap)
- 근거/가설: 등록 프로젝트 및 opt-in hook만 강제
- 완료 기준: 새 프로젝트 생성→등록→빌드/CI 테스트에서 게이트 누락·변조·혼용 모두 실패; 적용 범위 명시
- 선행: NOL-B01; 트랙: ui

### NOL-B03 · P1 · 비공개 역사 검증
- 상태: OPEN (known_gap)
- 근거/가설: 두 과거 ref 미확보; 공개 CI와 별도 HOLD
- 완료 기준: 실제 원본 또는 신뢰 가능한 공개 가능 영수증 확보; 없다면 명시적 HOLD
- 선행: 없음; 트랙: quality

### NOL-B04 · P0 · 전체 회귀
- 상태: OPEN (known_gap)
- 근거/가설: 최근 전수 기록 91/98 exit0, 6 HOLD, 1 FAIL; 최신 main 재실행 아님
- 완료 기준: 정확한 최신 SHA에서 98개 및 신규 진입점 재실행, 내부 skip/HOLD도 집계; 이전 검사와 동등 범위
- 선행: 없음; 트랙: quality

### NOL-B05 · P1 · Rust 전체 실행 성능
- 상태: OPEN (known_gap)
- 근거/가설: V3.3 N=30 Python median 46.9997ms vs Rust 47.6004ms, 미채택
- 완료 기준: 동일 머신·데이터·검증 범위 cold/warm p50/p95/p99 및 4언어 SHA; 느리면 그대로 기록
- 선행: NOL-B04; 트랙: performance

### NOL-B06 · P0 · 드리프트 사람 개입·경제성
- 상태: OPEN (known_gap)
- 근거/가설: 합성 복구 및 묶음 추정은 있으나 실제 사람 시간 미측정
- 완료 기준: 블라인드 데이터·동의한 실사용 평가, 실제 사람 시간과 복구오류 및 비용 분리; 비용 추정 명시
- 선행: NOL-B04; 트랙: proof

### NOL-B07 · P0 · 실제 AI 작업 자동 노드화
- 상태: OPEN (known_gap)
- 근거/가설: T14 오프라인 명시적 scan/record 구현; 자동 hooks·네트워크 없음
- 완료 기준: 동의한 합성 실제 CLI 작업→성공 증거→노드 후보→검증·버전 고정→다른 작업 재사용; 부작용과 승인 분리
- 선행: NOL-B04; 트랙: capture

### NOL-B08 · P0 · 프로젝트 간 슈퍼노드 연결
- 상태: OPEN (known_gap)
- 근거/가설: 브라우저 workspace 참조 범위
- 완료 기준: 서로 독립 프로젝트에서 버전 고정 그래프 참조 연결/해제·공유 의존성 유지; 내부 ID·주소 그대로
- 선행: NOL-B07; 트랙: capture

### NOL-B09 · P1 · 원격 자원 제자리 실행
- 상태: OPEN (known_gap)
- 근거/가설: 원격 파일 참조와 실행 호스트 구분; 범용 실행 미실증
- 완료 기준: 허용된 독립 원격 호스트 2개에서 참조/실행/해제와 장애 영수증; 복사 없는 실행 증명, 권한 없으면 HOLD
- 선행: NOL-B08; 트랙: capture

### NOL-B10 · P1 · 100K 실작업 규모
- 상태: OPEN (known_gap)
- 근거/가설: 135 실제 등록 노드와 100K 합성 시각화 구분
- 완료 기준: 합성 실행 그래프 실제 100K 연산, 메모리/latency/캐시·중단·오류; 시각화와 수치 분리
- 선행: NOL-B04; 트랙: performance

### NOL-B11 · P1 · 실제 모바일·접근성 장시간 검증
- 상태: OPEN (known_gap)
- 근거/가설: 에뮬레이션 일부 PASS, 물리 기기 및 장시간 미검증
- 완료 기준: 허용된 물리 테스트 기기에서 pinch/keyboard/reader/오류 및 memory/battery 실측; 미지원 HOLD
- 선행: NOL-B01; 트랙: ui

### NOL-B12 · P1 · 지연 조건 분기
- 상태: OPEN (known_gap)
- 근거/가설: eager select; lazy branch elimination HOLD
- 완료 기준: 선택되지 않은 branch 실행 0, 부작용 0, 조건 계약 및 캐시 무효화 검증
- 선행: NOL-B04; 트랙: performance

### NOL-B13 · P0 · 독립 재현·실제 수익
- 상태: OPEN (known_gap)
- 근거/가설: 유료 고객·돈 절감 실제 증거 미확보
- 완료 기준: 제3자 재현과 자발적 검토·유료 파일럿 합의/실제 수익 분리; 외부 연락 별도 승인
- 선행: NOL-B06; 트랙: proof

### NOL-B14 · P1 · 상태/인계 문서 일관성
- 상태: OPEN (known_gap)
- 근거/가설: STATUS와 HANDOFF에 오래된 기준 및 현재 상태 혼재
- 완료 기준: 최신 정확 SHA/CI/배포/적용 범위와 과거 기록 분리; 자동 문서 정합성 검사
- 선행: 없음; 트랙: quality

### NOL-B15 · P0 · 숨은 환경 상태
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 파일/환경/시간/권한 변경 시 캐시 오판
- 완료 기준: 환경 의존성 변경 주입; 결정론 계약·키·비결정성/권한 분리
- 선행: NOL-B04; 트랙: quality

### NOL-B16 · P0 · 연결 의미 변형
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 포트/단위/자료형 의미 불일치
- 완료 기준: 포트 순열·단위·형·버전 mismatch와 잘못 연결한 그래프 음성 테스트
- 선행: NOL-B04; 트랙: quality

### NOL-B17 · P0 · 캐시 노후화
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 의존성/버전 변경 후 오래된 결과
- 완료 기준: 경계·외부 변경·공유 의존성 단독 변형으로 영향 범위만 invalidate; stale 0
- 선행: NOL-B15, NOL-B16; 트랙: quality

### NOL-B18 · P0 · 병렬 AI 수정 충돌
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 복수 작업자가 동일 상태/파일 갱신
- 완료 기준: 동시 계획/커밋 conflict·crash·재시작; 충돌 감지·검증 후 병합 및 롤백
- 선행: NOL-B04; 트랙: capture

### NOL-B19 · P1 · 의미상 중복 노드
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 기존 의미와 동일한 노드를 새 ID로 생성
- 완료 기준: 정확 해시 중복과 의미 유사 후보 분리; 인간 확인 없이 의미 병합 금지
- 선행: NOL-B07; 트랙: capture

### NOL-B20 · P1 · 발견 비용 증가
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 10K 인덱스 실측을 넘어 규모 커질 때 검색 비용
- 완료 기준: 10K/100K/1M 합성 노드 탐색·메모리 p95 비교, 정답 검색 및 업데이트 검증
- 선행: NOL-B10; 트랙: performance

### NOL-B21 · P0 · CLI 모델/인증/잔량 변동
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 갱신·인증 만료·공유 quota·모델 사라짐; 현재 Claude/Codex smoke 정상
- 완료 기준: 공식 목록 갱신, quota 공유 인식, 실패 주입·대체 라우팅·실제 모델 영수증; 과금/권한 초과 금지
- 선행: 없음; 트랙: capture

### NOL-B22 · P0 · 악성 플러그인
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 해시만 일치하는 악성 코드/권한 오남용
- 완료 기준: 격리된 합성 fixture로 경로 탈출·권한·서명·네트워크 정책 거부 테스트; 실제 비밀 접근 금지
- 선행: NOL-B04; 트랙: quality

### NOL-B23 · P0 · 원격 부작용 중복
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: 요청 성공 후 응답 분실/네트워크 단절
- 완료 기준: 로컬 HTTP stub에서 idempotency·UNKNOWN·재조정·audit failure; 중복 효과 0
- 선행: NOL-B09, NOL-B18; 트랙: quality

### NOL-B24 · P0 · 검증 자체 사각지대
- 상태: UNVERIFIED (hypothesis)
- 근거/가설: 가설: CI가 가짜 PASS 또는 누락 fixture를 허용
- 완료 기준: 독립 oracle, negative controls, mutation/fault tests, raw receipts; 실패/HOLD 숨김 금지
- 선행: NOL-B04; 트랙: quality

## 참고 원본
- STATUS.md, HANDOFF.md, docs/design-gate.md, docs/design-gate-static-browser.md, docs/T14-auto-capture.md, docs/ops-checklist.md
- Case 0 및 V3.3 실측 기록: 실제 지연·사람시간·비용·검증 범위 구별.
- 완료 증거에는 candidate SHA, 실행 명령/exit, raw receipt SHA, 환경과 실제 모델 사용(없으면 0)을 첨부.
