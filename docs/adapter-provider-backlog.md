# Adapter/Provider Backlog

## 목적
이 문서는 `draft-spec` 확장 후보를 backlog로만 관리한다.

주의:
- 이 문서는 현재 제품 계약이 아니다.
- 실제 구현 우선순위는 새 product cut을 열 때 다시 결정한다.
- 현재 baseline은 [CLI Contract](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)와 [Roadmap](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md)를 따른다.

## 현재 Baseline
- 구현 완료:
  - `heuristic-bootstrap`
  - `openai-responses:<model-name>`
  - `openai-chat-completions:<model-name>`
- alias:
  - `heuristic`
  - `local-heuristic`
  - `openai-chat`
- 공통 계약:
  - fail-closed
  - evidence metadata 일관성
  - env validation
  - stubbed regression harness

## 승격 조건
아래를 만족할 때만 backlog 항목을 새 cut 후보로 올린다.

1. 현재 사용자 가치가 명확해야 한다.
2. 새 adapter가 deterministic core를 흔들지 않아야 한다.
3. env/timeout/retry/fail-closed 계약을 문서로 먼저 고정할 수 있어야 한다.
4. 최소 1개 fixture 또는 stubbed regression 묶음을 바로 추가할 수 있어야 한다.
5. `make check` baseline에 무리 없이 편입 가능해야 한다.

## 후보 분류
### 1. OpenAI-Compatible Provider 운영 가이드
- 상태:
  - 문서화 완료
  - [openai-compatible-provider-guide.md](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)
- 설명:
  - 현재 구현은 `OPENAI_BASE_URL`로 OpenAI-compatible endpoint를 붙일 수 있다.
  - 새 adapter 추가보다 운영 가이드와 regression 예시를 보강하는 방식이다.
- 기대 가치:
  - adapter 표면을 늘리지 않고 실제 연결 범위를 넓힐 수 있다.
- 필요한 일:
  - provider 예시 목록 정리
  - base URL, auth, known caveat 문서화
  - smoke 검증 순서 정리
- 처리 메모:
  - 운영 가이드 문서로 분리했고, backlog 항목 자체는 closeout된 것으로 본다.
- 우선순위:
  - `done`

### 2. `anthropic-messages:<model-name>`
- 설명:
  - Anthropic Messages API를 `draft-spec` adapter로 붙이는 후보다.
- 기대 가치:
  - OpenAI 계열 외 provider contract를 처음 검증할 수 있다.
- 후보 상태:
  - 다음 cut 승격 검토 가능
  - 구현 착수 전 contract 초안 필요
- 필요한 일:
  - API request/response parsing 추가
  - `ANTHROPIC_API_KEY` 등 env contract 정의
  - message content parsing fail-closed 규칙 추가
  - stub harness 확장
- contract 초안:
  - adapter id:
    - `anthropic-messages:<model-name>`
  - 필수 env:
    - `ANTHROPIC_API_KEY`
  - 선택 env:
    - `ANTHROPIC_BASE_URL`
    - `ANTHROPIC_HTTP_TIMEOUT`
    - `ANTHROPIC_HTTP_MAX_ATTEMPTS`
  - request surface:
    - `messages`
    - deterministic JSON-only prompt
    - bounded timeout/retry
  - response expectations:
    - 첫 text block에서 JSON 문자열을 추출
    - text block 부재, invalid JSON, schema mismatch는 fail-closed
  - evidence contract:
    - 기존 `adapter_id`, `model_label`, `model_resolution_source`, `requested_model` 유지
  - 최소 회귀 기준:
    - success
    - missing API key
    - invalid JSON
    - missing text block
    - retryable HTTP
    - non-retryable HTTP
- 리스크:
  - OpenAI 계열과 다른 payload contract로 테스트 표면이 크게 늘어난다.
- 보류 이유:
  - 지금은 provider 독립 확장보다 baseline 유지가 더 중요하다.
- 우선순위:
  - `medium-low`

### 3. `gemini-generate-content:<model-name>`
- 설명:
  - Google Gemini 계열 API를 붙이는 후보다.
- 기대 가치:
  - 다른 request/response shape에 대한 adapter registry 확장성 검증
- 필요한 일:
  - env contract 정의
  - response text extraction 규칙 정의
  - safety/block filtering 시 fail-closed 처리
  - stub regression 추가
- 리스크:
  - 응답 스키마와 실패 모드가 더 다양하다.
- 보류 이유:
  - MVP 이후 비용 대비 즉시 가치가 불분명하다.
- 우선순위:
  - `low`

### 4. Local/Offline Prompt Fixture Adapter
- 설명:
  - 원격 호출 없이 canned response fixture를 읽는 adapter 후보다.
- 기대 가치:
  - provider regression을 네트워크 없이 반복하기 쉬워진다.
- 필요한 일:
  - fixture file contract 정의
  - adapter id와 evidence 규격 정리
  - existing harness와 역할 분리
- 리스크:
  - 실제 사용자 가치보다 내부 테스트용 surface가 커질 수 있다.
- 보류 이유:
  - 현재 `tests/conftest.py` harness로도 대부분 회귀를 커버하고 있다.
- 우선순위:
  - `low`

## 다음 Cut으로 올릴 때 권장 순서
1. 실제 새 adapter가 필요하면 `anthropic-messages`를 첫 비교 후보로 검토한다.
2. Gemini나 local fixture adapter는 그 다음 단계에서 다시 본다.

## 지금 하지 않는 것
- provider 수를 늘리는 것 자체를 목표로 하지 않는다.
- 운영 DB write, multi DB, web UI와 같이 MVP 밖 범위를 섞지 않는다.
- adapter 후보 문서를 상태 문서로 다시 흘려보내지 않는다.
