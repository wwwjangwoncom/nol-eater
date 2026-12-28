# v3.0-alpha · local
Base 468f69d. Python 공통 I/O 호스트와 4개 연산 백엔드. python -m v3.verify N 으로 재검증. 각 영수증은 해당 입력에 한정. 미검증 항목 HOLD.
기준선 diff USAGE. agent_cli_route 8 통과. Chrome test_browser_demo.py 기존 오류 (#receipt JSONDecodeError). 보호 영역 유지.

## P1 · HTTP 및 gRPC JSON 검색과 버전 고정 다운로드, P-256 서명 변조 거부 · [검증](verification/v3/p1.json)

## P2 · SemVer 안정판, text→value→payload 왕복 · [검증](verification/v3/p2.json)

## P3 · 외부 임시 프로젝트 4종 정수 콜백 등록 실행 · [검증](verification/v3/p3.json)

## P4 · 원본 바이트 오프셋과 문서 순서별 노드 차이 · [검증](verification/v3/p4.json)

## P5 · 의존 그래프 증분 실행, 소형 로컬 poll 지연 실측 · [검증](verification/v3/p5.json)

## P6 · 내용 주소 기반 스냅샷, 부분 재실행과 변조 차단 · [검증](verification/v3/p6.json)

## P7 · 로컬 프로세스 풀과 두 HTTP 워커 DAG 결과 대조 · [검증](verification/v3/p7.json)

## P8 · 격리 실행 Windows Job과 사전 토큰 비용 제한 · [검증](verification/v3/p8.json)

## P9 · 3개 모의 제공자와 주입형 어댑터 및 재생 편차 측정 · [검증](verification/v3/p9.json)

## P10 · 워크플로 10종 각각 4언어 검증 · [검증](verification/v3/p10.json)

## P11 · 50,000회 고정 시드 퍼징 및 메모리 표본 · [검증](verification/v3/p11.json)

## P12 · Python 그래프 캐시 240회 ns 및 종료 시 RSS와 캐시 파일 바이트 · [검증](verification/v3/p12.json)

## P13 · Windows 실파일 및 POSIX 경로 모의 분석 · [검증](verification/v3/p13.json)

## P14 · v3 CLI 영수증 머클 체인과 별도 보관한 헤드 대조 · [검증](verification/v3/p14.json)

## P15 · Actions 및 컨테이너 정적 검사, 실제 빌드 HOLD · [검증](verification/v3/p15.json)

## P16 · 기여 및 보안 정책, 행동 강령, 변경 기록과 명세 검사 · [검증](verification/v3/p16.json)

## P17 · v2 커널 16개 및 v3 연산 13개와 SDK 교차 게이트 · [검증](verification/v3/p17.json)

## P18 · 프로파일 기반 실행 루프와 직렬화 개선, 동일 입력 다섯 구간 비교 · [검증](verification/v3/p18.json)

## P19 · Kamal 및 Chenghan용 50개 invalid-input과 최적화 후 warm 분포 · [검증](verification/v3/p19.json)

## P20 · v3.0-alpha 패키지 사전 검증 · [검증](verification/v3/p20.json)

P1–19의 커널 게이트 42개와 보호 경로, 채점기 확인. 실측 자료는 verification/v3/bench.csv, bench.json, feedback.md, invalid-input.json에 저장. v3.release는 로컬 브랜치 번들과 소스 ZIP을 만들고 ZIP의 CLI를 실행한다.

### 최적화 전후

10,000노드 Python, 15회 중앙값(ms). 동일 그래프의 다섯 측정 구간이며 개별 변경의 독립 효과는 미측정. 프로파일 원자료는 p18.json.

구간 | 이전 | 개선 후
---|---:|---:
전체 실행 | 46.5469 | 11.2658
다수 하위 노드 | 6.8307 | 2.7582
말단 노드 | 3.4711 | 1.9831
변경 없음 | 1.8753 | 0.0010
JSON 직렬화 | 9.8605 | 1.1316

### 검증 경계와 HOLD

- 4/4 게이트는 결정론적 연산 또는 명시된 테스트 출력에 적용. Python 공통 호스트에서 네트워크, 감시, 스케줄링, 프로세스 제한, 계측과 파일을 처리한다. 독립적인 네 언어 호스트 전체 동등성은 HOLD.
- P4 blame은 그래프 의존 순서를 적용한다. P5 파일 교체 중 공유 오류를 수정했다. 실제 watch 명령, 4노드 중 3개 재실행, 백엔드당 20회 출력 일치. 최종 최대 9.0945ms. 수정 전 C++ 10.6187ms. 모든 부하에서 10ms 보장은 HOLD.
- P8 guarded 경로에서 CPU, 메모리, 시간과 사전 신고한 비용 및 토큰을 제한한다. P9 유료 호출 없음. P10 정적 검사 규칙은 제한적이다. P11 누수 검사는 Python 캐시의 잔류 할당량 표본이다. P12는 2층 DAG와 로컬 파일 캐시 대상이다.
- P14 v3 CLI 결과와 감시 이벤트를 기록한다. 직접 SDK 호출과 기존 v2 경로는 자동 기록하지 않는다. 외부에 보관한 헤드가 있어야 전체 재작성과 절단을 구분할 수 있다. 불변 저장소는 HOLD.
- 실제 Linux, Docker 및 GitHub Actions 실행 HOLD. P19는 요청에 명시된 경계와 분포 기준으로 구성했다. 원문 피드백 대조는 미검증.
- 회귀 검사에서 기존 Chrome 테스트의 접힌 영수증 inner_text() JSON 오류 재현. 파일을 수정하지 않고 메모리에서 text_content()로 읽어 6회 실행, CLI 대조 5회, 변조 차단 통과. 원본 테스트는 HOLD. 나머지 unittest 6건과 agent_cli_route 8건 통과.
