# T15 · 완료 검사와 게시 준비

기준은 T14 2d0857f이다. 기존 고정 레지스트리를 보존하면서 별도 목록과 run, inspect 명령을 추가했다.
5개 노드는 네 언어가 각각 계산한다. 공통 채널 표와 GraphQL 문장은 src/cli/t15/policy.json에 있다.
게시 요청 및 자격 증명 조회는 수행하지 않는다.

## 실행

    python nol.py list --t15
    node nol.mjs inspect launch.media_upload_pack.v1
    python nol.py run reply.check_nol_offer.v1 --input -
    node nol.mjs run launch.channel_media_caps.v1 --input -

마지막 두 명령은 표준 입력으로 UTF-8 JSON 객체 하나를 받는다. 파일에서 리디렉션하거나 --input 뒤에 직접 JSON을 지정해도 된다.
네이티브 실행 파일도 run부터 같은 인자를 사용한다. 출력은 키 정렬, 압축 UTF-8 JSON과 LF 한 바이트다.
입력에는 중복 키, 잘못된 유니코드나 소수형 정수를 쓰지 않는다. 최대 2,000,000바이트다.

## 계약

- qa.require_4lang_parity.v1은 languages의 python, js, rust, cpp마다 exit_code 정수 0과 output_sha256 소문자 64자리 일치를 요구한다.
  누락 및 비정상 종료는 MISSING_LANGUAGE_PARITY, 해시 불일치나 잘못된 해시는 HASH_MISMATCH로 종료 코드 2를 반환한다.
  단독 게이트는 제출된 값만 검사한다. 실제 프로세스 실행과 해시 계산은 tests/t15_parity.py에서 수행한다.
- reply.check_nol_offer.v1의 repeated_action, manual_rule, new_gate 중 하나가 참이면 has_nol_offer_button이 참이어야 한다.
  already_nol, small_talk은 예외다. 불리언 신호를 사용하며 대화 원문을 분석하지 않는다.
- launch.channel_media_caps.v1은 channel, format, body와 phone_verified를 사용한다. Peerlist MP4는 PNG_CARD,
  Hashnode에 노출된 HTTP(S) URL은 RAW_URL, YouTube 전화 미확인은 링크 경고와 AUTO 썸네일을 반환한다.
- launch.media_upload_pack.v1은 추가로 width, height, bytes 양의 정수와 alt, body를 받는다.
  예시 입력은 {"channel":"peerlist","format":"mp4","body":"시연","alt":"실행 화면","width":1280,"height":720,"bytes":100000}이다.
  채널은 x, peerlist, hashnode, youtube, github_discussions, github_profile_readme다.
  정책 표의 순서는 최대 폭, 높이, 바이트, 본문 제한(0은 제한 미설정), 허용 출력 형식이다.
  해상도와 용량은 이 프로젝트의 보수적인 작업 기준이며 서비스의 최신 최대치로 보장하지 않는다.
  Peerlist는 기존 코드와 같이 UTF-16 단위 480, X는 가중치 280과 일반 영문 HTTP(S) 링크 23을 사용한다.
  복합 이모지 등은 WEIGHT_REVIEW로 보류한다. 모든 URL 문법이나 공식 twitter-text와의 완전한 일치는 검증하지 않았다.
  본문 초과나 용량 초과 시 임의로 자르지 않고 HOLD한다.
- launch.publish_api.v1은 channel, title, body와 metered=false, api_available=true, authenticated=true,
  token_available=true, write_scope=true가 필요하다. 실제 토큰을 입력하지 않는다.
  권한 신호는 호출자가 사전에 검증하여 전달한다. X 및 종량제 여부 미확인, 권한 미확인, 미지원 채널은 HOLD된다.
  GitHub Discussions는 repository_id와 category_id, 프로필 README 갱신은 owner와 기존 파일 sha,
  Hashnode는 publication_id와 pro=true가 추가로 필요하다. READY는 페이로드 생성 상태이며 published는 항상 false다.
  URL과 요청 본문만 반환한다. 실제 발행, 실계정 권한, 응답 시간은 검증 범위 밖이다.

## 미디어 파일 생성

노드가 반환한 CONVERT는 변환 지시다. 아래 공통 실행기가 원본을 측정한 후 선택한 언어의 지시에 따라 FFmpeg로 변환하고
같은 노드로 출력 파일을 재검사한다. 표준 입력으로 channel, body, alt 등 메타데이터를 전달한다.
첫 인자에 python, js 또는 Rust/C++ 실행 파일 경로를 쓴다. 출력 경로는 비어 있어야 하며 하드링크 지원이 필요하다.

    python tools/t15_pack.py python input.mp4 card.png < metadata.json

## 재현과 완료 판정

Windows x64 VS 2022 개발자 명령 프롬프트, Python 3.13, Node 24, Rust stable, FFmpeg 또는 imageio-ffmpeg 환경에서 실행한다.

    python -m pip install --target .git/headers nlohmann_json==3.12.0 --no-deps
    python src/cli/t15/build_cpp.py .git/build .git/headers/nlohmann_json/include
    cargo build --locked --manifest-path src/cli/t15/Cargo.toml --target-dir .git/build
    python tests/t15_parity.py .git/build/debug/nol-t15.exe .git/build/t15.exe receipt.json

시험 시작 시 영수증을 HOLD로 초기화한다. 각 언어에 같은 입력 바이트를 전달하고 실제 stdout 전체를 LF 포함 비교한다.
성공 사례마다 4개 언어로 게이트를 재실행한다. 의도적인 반려 시험은 완료 근거에서 분리한다.
다섯 노드 모두 통과하고 네 경로가 만든 PNG까지 일치해야 최종 PASS가 기록된다.
합성 데이터와 모의 권한으로 오프라인 동작을 검증한다.

## API 참고

- [GitHub Discussions](https://docs.github.com/en/graphql/reference/discussions)
- [GitHub Contents](https://docs.github.com/en/rest/repos/contents)
- [Hashnode GraphQL 접근 공지](https://hashnode.com/changelog/2026-05-13-graphql-api-paid-access)
