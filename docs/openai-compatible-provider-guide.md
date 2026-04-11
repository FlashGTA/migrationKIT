# OpenAI-Compatible Provider Guide

## 목적
이 문서는 현재 구현된 `openai-responses` / `openai-chat-completions` adapter를 OpenAI-compatible endpoint에 연결할 때 필요한 운영 기준을 정리한다.

주의:
- 이 문서는 새 adapter 계약을 추가하지 않는다.
- 현재 구현 계약은 [cli-contract.md](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)를 따른다.
- provider마다 compatibility 수준이 다를 수 있으므로, 실제 연결 전 smoke 검증을 먼저 수행한다.

## 현재 지원 표면
- `openai-responses:<model-name>`
  - endpoint: `/v1/responses`
- `openai-chat-completions:<model-name>`
  - endpoint: `/v1/chat/completions`
  - alias: `openai-chat:<model-name>`

공통점:
- `OPENAI_API_KEY` 사용
- `OPENAI_BASE_URL`로 base URL override 가능
- `OPENAI_DRAFT_MODEL` fallback 가능
- `OPENAI_HTTP_TIMEOUT`, `OPENAI_HTTP_MAX_ATTEMPTS` 사용
- fail-closed / deterministic post-processing 유지

## 필수 확인 항목
연결하려는 endpoint가 아래를 만족해야 한다.

1. OpenAI-style bearer auth를 받는다.
2. `application/json` request/response를 받는다.
3. `/v1/responses` 또는 `/v1/chat/completions` 중 필요한 경로를 실제로 제공한다.
4. JSON schema 형식 요청을 무시하지 않거나, 최소한 JSON 문자열 응답을 안정적으로 돌려준다.
5. timeout/retry 상황에서 명확한 HTTP status 또는 네트워크 오류를 돌려준다.

## 환경 변수
- `OPENAI_API_KEY`
  - 필수
- `OPENAI_BASE_URL`
  - optional
  - 예: `https://example-provider.test`
  - 내부 구현에서 뒤에 `/v1/responses`, `/v1/chat/completions`를 붙인다.
- `OPENAI_DRAFT_MODEL`
  - optional
  - `--model openai-responses:`처럼 suffix가 비어 있을 때 fallback으로 사용
- `OPENAI_HTTP_TIMEOUT`
  - optional, default `30`
  - numeric이고 0보다 커야 한다
- `OPENAI_HTTP_MAX_ATTEMPTS`
  - optional, default `3`
  - integer `1..5`

## 실행 예시
### Responses Adapter
```bash
OPENAI_API_KEY=provider-key \
OPENAI_BASE_URL=https://provider.example \
./.venv/bin/smk --project-dir ./demo draft-spec \
  --source fixtures/members.csv \
  --schema schemas/target-schema.yaml \
  --model openai-responses:gpt-5.2 \
  --out specs/draft-spec.yaml
```

### Chat Completions Adapter
```bash
OPENAI_API_KEY=provider-key \
OPENAI_BASE_URL=https://provider.example \
./.venv/bin/smk --project-dir ./demo draft-spec \
  --source fixtures/members.csv \
  --schema schemas/target-schema.yaml \
  --model openai-chat:gpt-5.2 \
  --out specs/draft-spec.yaml
```

## Smoke 검증 순서
새 provider를 붙일 때는 아래 순서로 확인한다.

1. `OPENAI_API_KEY`, `OPENAI_BASE_URL`만 넣고 작은 fixture로 `draft-spec` 실행
2. evidence 파일에 `adapter_id`, `model_label`, `model_resolution_source`가 기대값으로 남는지 확인
3. invalid auth, invalid base URL, timeout 값을 넣어 fail-closed 되는지 확인
4. 응답 payload가 JSON schema를 지키지 않을 때 명시적으로 실패하는지 확인
5. 필요하면 [tests/conftest.py](/Users/Agent/ps-workspace/migration-kit/tests/conftest.py) harness로 stub 회귀를 추가

## Known Caveats
- “OpenAI-compatible”라고 해도 `/v1/responses`를 지원하지 않을 수 있다.
- `chat/completions`는 지원하지만 `response_format.json_schema`를 완전히 지키지 않을 수 있다.
- provider가 reasoning metadata나 safety wrapper를 덧씌우면 JSON extraction이 깨질 수 있다.
- base URL 뒤에 이미 `/v1`이 붙은 값을 넣으면 현재 구현 경로와 충돌할 수 있다.
- 현재 제품은 provider별 custom auth header를 지원하지 않는다.

## 운영 원칙
- 먼저 `openai-responses`를 시도하고, 호환성이 약하면 `openai-chat-completions`를 대안으로 본다.
- provider별 특수 처리가 필요하면 운영 가이드가 아니라 새 adapter cut 후보로 승격한다.
- 운영 문서만으로 해결 가능한 범위는 [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)의 “OpenAI-Compatible Provider 운영 가이드”로 닫는다.
