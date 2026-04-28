# Migration Kit CLI Contract

## 목적
MVP의 사용자 표면을 `Blue Team / Red Team 중심 CLI`로 고정한다.

주의:
- `workflow-init`, `workflow-advance`, `workflow-status`는 현재 사용자용 마이그레이션 기능 계약의 중심이 아니다.
- 이 명령들은 이 저장소 개발 루프를 추적하기 위한 내부 하네스로 우선 사용한다.

## Binary
- `smk`

## Global Rules
- 모든 명령은 `--project-dir` 또는 현재 작업 디렉터리를 기준으로 동작한다.
- 모든 실행은 `run_id`를 반환한다.
- 실패 시 exit code는 0이 아니어야 한다.
- unknown option, unknown field, unsupported transform은 fail-closed로 처리한다.

## 대표 사용 순서
1. `smk init`
2. `smk draft-spec`
3. `smk validate-spec`
4. `smk approve-spec`
5. `smk dry-run`
6. `smk reconcile`
7. 필요 시 `smk export-load`

빠른 입문 설명은 [getting-started.md](/Users/Agent/ps-workspace/migration-kit/docs/getting-started.md)를 먼저 본다.

## Core Commands
### Role Framing
- Blue Team:
  - `smk init`
  - `smk draft-spec`
  - `smk validate-spec`
  - `smk approve-spec`
  - `smk dry-run`
- Red Team:
  - `smk reconcile`
- Optional Execution:
  - `smk export-load`

### `smk init`
프로젝트용 기본 디렉터리와 샘플 spec 파일을 만든다.

예시:
```bash
smk init migration-demo
```

출력:
- `specs/mapping-spec.yaml`
- `schemas/target-schema.yaml`
- `reports/`
- `artifacts/`

## Internal Development Harness
이 섹션의 명령은 `Migration Kit` 제품을 개발하는 내부 절차 추적용이다.

### `smk workflow-init`
정책 선언 파일을 기준으로 공통 delivery loop 상태를 초기화한다.
`--roadmap`를 같이 주면 roadmap phase 완료까지 자동 루프되는 상태를 만든다.
policy는 `semantics`를 통해 stage/decision 이름 variation을 선언할 수 있다.

예시:
```bash
smk workflow-init \
  --policy policies/delivery-loop.yaml \
  --roadmap docs/roadmap.md \
  --goal "계획-검토-작업-검수 루프를 반복한다" \
  --out-dir workflows/delivery-loop
```

variation 예시:
```bash
smk workflow-init \
  --policy policies/variation-loop.yaml \
  --goal "variation semantics 검증" \
  --out-dir workflows/variation-loop
```

출력:
- `workflow-state.json`
- `events/*.json`
- optional roadmap progress snapshot

지원 semantics 예시:
- `plan_stage_id`
- `review_stage_id`
- `work_stage_id`
- `inspect_stage_id`
- `phase_completion_stage_id`
- `ready_decision`
- `revise_decision`
- `pass_decision`
- `blocked_decision`

### `smk workflow-advance`
현재 stage를 완료 처리하고 정책에 따라 다음 stage 또는 다음 cycle로 이동한다.
roadmap가 연결된 workflow에서는 `inspect/pass`가 마지막 phase가 아니면 workflow를 종료하지 않고 다음 phase의 `plan`으로 자동 이동한다.

예시:
```bash
smk workflow-advance \
  --workflow workflows/delivery-loop \
  --summary "계획 초안 정리 완료" \
  --decision ready \
  --artifact docs/plan.md
```

출력:
- updated `workflow-state.json`
- new workflow event log

### `smk workflow-status`
현재 loop의 cycle, stage, status를 조회한다.
roadmap가 연결된 경우 현재 phase id/title도 함께 조회한다.

## Product Commands
### `smk draft-spec`
Blue Team이 검토할 매핑/검증 스펙 초안을 만든다.
현재 MVP bootstrap은 원격 AI 호출 없이 `heuristic-bootstrap`으로 source/schema/code table/hints를 읽어 초안을 만든다.
`--model`은 adapter registry를 통해 해석된다.
현재 지원 adapter:
- `heuristic-bootstrap`
- `openai-chat-completions:<model-name>`
- `openai-responses:<model-name>`

alias:
- `heuristic`
- `local-heuristic`
- `openai-chat`

registry 규칙:
- 같은 adapter id를 다른 handler로 중복 등록하지 않는다

예시:
```bash
smk draft-spec \
  --source data/source.xlsx \
  --sheet members \
  --schema schemas/target-schema.yaml \
  --code-table refs/status-codes.csv \
  --out specs/mapping-spec.yaml
```

필수 입력:
- `--source`
- `--schema`
- `--out`

선택 입력:
- `--sheet`
- `--code-table`
- `--hints`
- `--model`

`openai-responses` 사용 시:
- `OPENAI_API_KEY` 필요
- `OPENAI_BASE_URL` optional
- `--model openai-responses:<model-name>` 또는 `OPENAI_DRAFT_MODEL` 필요
- `--model openai-responses:`처럼 suffix가 비어 있으면 `OPENAI_DRAFT_MODEL` fallback을 사용한다
- `OPENAI_HTTP_TIMEOUT` optional, default `30`
- `OPENAI_HTTP_MAX_ATTEMPTS` optional, default `3`
- `OPENAI_HTTP_TIMEOUT`은 numeric이고 0보다 커야 한다
- `OPENAI_HTTP_MAX_ATTEMPTS`는 integer이고 `1..5` 범위여야 한다

`openai-chat-completions` 사용 시:
- `OPENAI_API_KEY` 필요
- `OPENAI_BASE_URL` optional
- `--model openai-chat-completions:<model-name>` 또는 `OPENAI_DRAFT_MODEL` 필요
- alias `openai-chat:<model-name>` 지원
- `OPENAI_HTTP_TIMEOUT` optional, default `30`
- `OPENAI_HTTP_MAX_ATTEMPTS` optional, default `3`
- `OPENAI_HTTP_TIMEOUT`과 `OPENAI_HTTP_MAX_ATTEMPTS` 검증 규칙은 `openai-responses`와 동일하다

현재 bootstrap 지원 형식:
- `--code-table csv`: `field,source,target` 헤더
- `--code-table yaml`: `fields.<field_name>.<source_value>=<target_value>` 매핑
- `--hints yaml`: `field_hints.<field_name>` 아래에 `source_column`, `source_columns`, `transform`, `default`, `allowed_values`, `code_map`
- `--source xlsx`:
  - 단일 시트면 `--sheet` 없이 허용
  - 다중 시트면 `--sheet` 필수
  - 없는 시트명, duplicate header는 fail-closed

출력:
- mapping spec file
- evidence summary file
- generated spec은 validator가 이해하는 지원 transform만 사용한다
- match가 불확실한 optional field는 spec에 넣지 않고 evidence에 `included_in_spec=false`로 남긴다
- evidence summary는 `adapter_id`, `model_label`, `model_resolution_source`, `requested_model`을 남긴다
- `openai-responses`, `openai-chat-completions` 모두 최종 spec 작성은 결정론적 post-processing을 거친다
- LLM/adapter는 spec 초안 보조만 하고, approval과 verdict를 대신하지 않는다

### `smk validate-spec`
스펙 문법과 참조 무결성을 검증한다.

예시:
```bash
smk validate-spec --spec specs/mapping-spec.yaml
```

출력:
- validation summary to stdout
- `reports/validation-report.json`

### `smk approve-spec`
Blue Team이 검토한 spec을 review candidate 상태로 고정한다.

예시:
```bash
smk approve-spec --spec specs/mapping-spec.yaml --approver lead01 --note "reviewed with code table"
```

출력:
- approval metadata
- updated spec status

### `smk dry-run`
Blue Team 계획을 기준으로 source와 spec을 읽어 row-level classification을 수행한다.
내부 개발 하네스와 연결할 때는 `--workflow`를 사용해 `work -> inspect`를 자동 반영할 수 있다.
`--sheet`를 주지 않으면 `spec.source.sheet`를 우선 사용한다.

예시:
```bash
smk dry-run \
  --source data/source.xlsx \
  --sheet members \
  --spec specs/mapping-spec.yaml \
  --out-dir runs/20260319-01 \
  --workflow workflows/repo-delivery
```

출력:
- `dry-run-summary.json`
- `rejects.csv`
- `load-preview.csv`
- assessment evidence for reconcile
- `rejects.csv`의 `source_value`와 원천 컬럼 값은 기본적으로 masking된다

### `smk export-load`
dry-run 통과 행만 적재용 artifact로 만든다.

주의:
- `export-load`는 보조 기능이다.
- Red Team verdict 이후에만 의미가 있다.
- MVP의 핵심 가치는 적재 실행보다 Blue/Red 구조의 품질 향상이다.

예시:
```bash
smk export-load \
  --run runs/20260319-01 \
  --format csv \
  --out artifacts/load-20260319-01.csv
```

출력:
- `load artifact`
- `export-load-summary.json` with checksum, size, row count, header metadata

### `smk reconcile`
Red Team이 source/load/reject 결과를 비교하고 verdict와 sign-off report를 만든다.
내부 개발 하네스와 연결할 때는 `--workflow`를 사용해 `inspect -> pass|revise|blocked`를 자동 반영할 수 있다.

예시:
```bash
smk reconcile \
  --run runs/20260319-01 \
  --out reports/sign-off-20260319-01.md \
  --workflow workflows/repo-delivery
```

출력:
- sign-off report
- machine-readable summary
- linked export artifact summary when available
- verdict summary: `go | review-needed | blocked`
- blocker/review issue summary
- field issue summary
- top rejected rows
- sample review evidence
- verdict factors
- recommended next action
- remediation summary
- `pii_safe_default=true`
- export artifact summary가 실제 파일과 다르면 fail-closed 한다

## Output Contract
각 run 디렉터리는 최소 아래 파일을 가진다.
- `run.json`
- `dry-run-summary.json`
- `rejects.csv`
- `load-preview.csv`
- `reconciliation-summary.json`

## Error Codes
- `2`: invalid CLI usage
- `3`: spec validation failed
- `4`: source parsing failed
- `5`: dry-run failed
- `6`: export failed
- `7`: reconciliation failed
- `8`: spec approval missing
- `9`: workflow auto-link failed
- `10`: draft-spec bootstrap failed

## UX Rules
- stdout에는 사람용 요약을 출력한다.
- 상세 결과는 항상 파일로 남긴다.
- reject가 있으면 조용히 성공 처리하지 않는다.
- 승인되지 않은 spec은 `export-load`를 실행하지 못한다.
- `run_id`, `spec_version`, `source_row_count`, `loadable_row_count`, `rejected_row_count`를 항상 노출한다.
- `reconcile`는 가능하면 최종 verdict를 함께 노출한다.
- `dry-run` 결과는 Blue Team 실행 근거이면서 Red Team 공격 입력이어야 한다.
