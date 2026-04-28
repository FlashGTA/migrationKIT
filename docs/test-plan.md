# Migration Kit Test Plan

## 목적
MVP가 `재현 가능성`, `설명 가능성`, `fail-closed` 원칙을 만족하는지 검증한다.

재정의 이후에는 `Blue Team 계획 품질`, `Red Team 검수 정확성`, `판정 근거`가 핵심 검증 축이다.

## Test Matrix
### 1. Contract Tests
- valid `target-schema.yaml` loads successfully
- invalid spec fails with explicit error
- unknown target field fails
- unsupported transform fails
- approval 없는 spec은 export 단계에서 차단된다
- roadmap-linked workflow는 phase heading을 읽고 현재 phase를 상태에 저장한다

### 2. Parser Tests
- UTF-8 CSV parses correctly
- xlsx single-sheet parsing works
- `spec.source.sheet`가 있으면 CLI `--sheet` 없이도 해당 시트를 사용한다
- missing sheet fails explicitly
- duplicate headers are detected
- `draft-spec`도 xlsx 다중 시트에서 `--sheet` 누락 시 fail-closed 해야 한다
- `draft-spec`도 xlsx missing sheet, duplicate header를 명시적으로 차단해야 한다

### 3. Validation Tests
- required field violation becomes reject
- type mismatch becomes reject
- unknown code becomes reject
- unique key duplication becomes reject or warning by spec

### 4. Dry-run Tests
- same source + same spec => same row classification
- row issue includes row number and field name
- mixed success/reject cases produce correct counts
- Blue Team dry-run 결과가 Red Team 검수 입력으로 충분한지 확인
- 저장소 고정 fixture `members`, `members-review-needed`, `members-zero-loadable`, `members-export-integrity`, `applications`가 기대 verdict와 fail-closed 경로를 재현한다

### 5. Artifact Tests
- `rejects.csv` includes masked values and issue codes by default
- `load artifact` excludes rejected rows
- `export-load-summary.json` records checksum, size, header, row count
- `sign-off-report.md` matches machine-readable summary
- `sign-off-report.md`는 `Decision`, `Evidence Artifacts`, `Recommended Actions` 섹션을 가진다
- summary/report/evidence는 `pii_safe_default=true`를 남긴다

### 6. Reconciliation Tests
- source/load/reject counts add up correctly
- code distribution diff is reported when enabled
- rerun with new spec version creates separate run metadata
- verdict가 counts와 rule summary에 모순되지 않는다
- Red Team verdict가 remediation summary와 연결된다
- `unknown_code` 같은 blocker issue는 `blocked`로 분류된다
- blocker가 없어도 loadable row가 0이면 `blocked`로 분류된다
- `required_missing`, `rule_violation`, `type_mismatch`는 `review-needed` 근거로 남는다
- unclassified issue만 있어도 `review-needed`와 `unclassified_issue_summary`가 남아야 한다
- reconciliation summary는 `field_issue_summary`, `top_row_issue_summary`, `sample_issues`를 남긴다

### 7. Workflow Harness Tests
- `inspect -> revise`는 같은 roadmap phase 안에서 다음 cycle의 `plan`으로 복귀한다
- `inspect -> pass`는 마지막 phase 전에는 다음 roadmap phase의 `plan`으로 이동한다
- 마지막 roadmap phase의 `inspect -> pass`만 workflow를 완료시킨다
- custom policy의 stage/decision variation에서도 roadmap completion과 auto-link가 유지된다

### 8. AI Boundary Tests
- AI suggestion is stored as draft evidence only
- AI suggestion never marks row as loadable directly
- unsupported AI suggestion is rejected by deterministic validator
- `draft-spec` bootstrap은 evidence file을 남기고, unsupported hint/code-table format은 fail-closed 한다
- unknown adapter name은 명시적으로 실패하고, supported adapter/alias 목록을 노출한다
- heuristic adapter alias는 `heuristic-bootstrap`으로 정규화돼 같은 결과를 내야 한다
- `openai-chat` alias는 `openai-chat-completions`으로 정규화돼 같은 결과를 내야 한다
- `openai-responses:`처럼 model suffix가 비어 있으면 `OPENAI_DRAFT_MODEL` fallback을 사용할 수 있어야 한다
- evidence metadata는 `default`, `requested`, `env-fallback` 같은 model resolution source를 남겨야 한다
- `openai-responses:<model-name>` 경로는 `tests/conftest.py`의 공용 harness로 회귀 검증 가능해야 한다
- `openai-chat-completions:<model-name>` 경로도 같은 harness 패턴으로 회귀 검증 가능해야 한다
- `OPENAI_HTTP_TIMEOUT` invalid value는 즉시 fail-closed 해야 한다
- `OPENAI_HTTP_MAX_ATTEMPTS` invalid value는 즉시 fail-closed 해야 한다
- `openai-chat-completions`도 `OPENAI_API_KEY` 없으면 즉시 fail-closed 해야 한다
- transient network failure에서 bounded retry 후 성공 가능해야 한다
- retryable HTTP `429`, `500`은 bounded retry 대상이어야 한다
- non-retryable HTTP `4xx` 계열은 즉시 fail-closed 해야 한다
- invalid JSON payload, missing output_text, missing chat message content는 fail-closed 해야 한다
- conflicting duplicate adapter registration은 즉시 차단해야 한다

### 9. Approval Gate Tests
- `approve-spec` 이후에만 `export-load` 가능
- 다른 spec version approval을 재사용할 수 없음
- approval metadata가 report와 audit에 남음
- tampered export artifact는 `reconcile`에서 fail-closed 한다

## Required End-to-End Scenarios
- happy path: Blue Team 계획이 Red Team review에서 `go`
- partial reject path: Blue Team 계획이 `review-needed`
- all reject path: spec mismatch로 `blocked`
- rerun path: Blue Team 수정 후 Red Team 재검수
- drift path: code table 변경으로 Red Team이 재검증 요구

## Out of Scope
- 다중 시트 엑셀
- 실제 PostgreSQL bulk load execution
- 웹 UI 테스트

## Pass Criteria
- fail-closed 경로에서 침묵 성공이 0건일 것
- 핵심 CLI 흐름이 샘플 fixture 네 개에서 재현 가능할 것
- sign-off report 수치 불일치가 0건일 것
- verdict가 근거 없이 생성되는 경우가 0건일 것
- Blue Team과 Red Team 산출물이 서로 역할상 구분될 것

## Execution Baseline
- 로컬 개발 환경 준비:
  - `make setup-dev`
- 기본 검증 진입점:
  - `make check`
- `make check`는 아래를 순서대로 수행한다.
  - `python -m compileall src tests`
  - `python -m pytest -q`
- editable install과 dev dependency 준비는 `make setup-dev` 단계에서 먼저 수행한다.
- CI도 같은 스크립트 `scripts/check.sh`를 사용해 동일 절차를 실행한다.
