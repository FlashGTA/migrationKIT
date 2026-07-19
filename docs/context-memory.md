# Migration Kit Context Memory

## 목적
새 세션에서 현재 상태를 빠르게 복구하기 위한 최소 작업 메모다.

## 우선 읽기 순서
1. 이 문서
2. [Roadmap](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md)
3. [Getting Started](/Users/Agent/ps-workspace/migration-kit/docs/getting-started.md)
4. [Next Product Cut](/Users/Agent/ps-workspace/migration-kit/docs/next-product-cut.md)
5. [Adapter/Provider Backlog](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)
6. [OpenAI-Compatible Provider Guide](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)
7. [MVP Spec](/Users/Agent/ps-workspace/migration-kit/docs/mvp-spec.md)
8. [CLI Contract](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)
9. [Implementation Plan](/Users/Agent/ps-workspace/migration-kit/docs/implementation-plan.md)

## 현재 상태
- MVP 핵심 흐름 완료
- 구현된 사용자 명령:
  - `smk init`
  - `smk draft-spec`
  - `smk validate-spec`
  - `smk approve-spec`
  - `smk dry-run`
  - `smk export-load`
  - `smk reconcile`
- 구현된 내부 하네스:
  - `smk workflow-init`
  - `smk workflow-advance`
  - `smk workflow-status`
- 로드맵 상태:
  - 완료: Phase 1-6, `roadmap wrap-up`
  - 진행중: 없음
- 선택된 next cut:
  - `draft-spec adapter expansion`
  - 상태: closeout 완료
- 후속 adapter/provider 검토:
  - [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)에서만 관리
- OpenAI-compatible 운영 참고:
  - [openai-compatible-provider-guide.md](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)
- 사용자 입문 문서:
  - [getting-started.md](/Users/Agent/ps-workspace/migration-kit/docs/getting-started.md)
  - README는 제품 개요와 빠른 시작, Getting Started는 전체 실행 절차와 verdict 해석을 담당한다.

## 핵심 동작 메모
### `draft-spec`
- adapter registry 뒤에서 동작
- 지원 adapter:
  - `heuristic-bootstrap`
  - `openai-chat-completions:<model-name>`
  - `openai-responses:<model-name>`
  - alias: `heuristic`, `local-heuristic`, `openai-chat`
- registry는 conflicting duplicate adapter registration을 차단한다
- evidence:
  - `adapter_id`
  - `model_label`
  - `model_resolution_source`
  - `requested_model`
- AI 결과만으로 최종 spec을 확정하지 않고 결정론적 post-processing 수행
- `openai-responses`는 invalid JSON / missing output_text에서 fail-closed
- `openai-chat-completions`는 missing message content에서 fail-closed

### `dry-run`
- `csv`, `xlsx` 단일 시트 지원
- `--sheet`가 없으면 `spec.source.sheet` 우선
- 주요 산출물:
  - `run.json`
  - `dry-run-summary.json`
  - `rejects.csv`
  - `load-preview.csv`
  - `blue-team-evidence.json`
  - `red-team-review-input.json`

### `reconcile`
- verdict:
  - `go`
  - `review-needed`
  - `blocked`
- sign-off/report summary에 포함:
  - blocker/review issue summary
  - unclassified issue summary
  - field issue summary
  - top rejected rows
  - sample review evidence
  - remediation summary
  - recommended next action
  - optional export artifact summary

### `export-load`
- 승인된 spec과 dry-run 결과 기준
- `export-load-summary.json`:
  - `artifact_sha256`
  - `artifact_size_bytes`
  - `artifact_row_count`
  - `artifact_header`
  - `spec_path`
  - `load_preview_path`
- `reconcile`는 export artifact 불일치 시 fail-closed

### workflow 하네스
- 제품 중심 기능이 아니라 저장소 개발 루프용
- roadmap-linked loop와 policy `semantics` variation 지원
- `dry-run --workflow`, `reconcile --workflow`는 stage auto-link 지원
- baseline policy:
  - [delivery-loop.yaml](/Users/Agent/ps-workspace/migration-kit/policies/delivery-loop.yaml)
  - [variation-loop.yaml](/Users/Agent/ps-workspace/migration-kit/policies/variation-loop.yaml)

## Fail-Closed 기준
- unknown field
- unsupported transform
- unsupported transform params
- spec approval missing
- bad source parsing
- unknown draft adapter
- export artifact summary와 실제 파일 불일치

## PII-Safe 기본 정책
- review/report/evidence masking 우선
- `rejects.csv`의 source 값과 원천 컬럼 값은 `redacted:<hash>` 형태
- `draft-spec` evidence sample도 masking
- summary/report에는 `pii_safe_default=true`

## 고정 Baseline
- fixture:
  - [members](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/members)
  - [members-review-needed](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/members-review-needed)
  - [members-zero-loadable](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/members-zero-loadable)
  - [members-export-integrity](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/members-export-integrity)
  - [applications](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/applications)
- adapter edge case:
  - heuristic alias normalization
  - `openai-chat` alias normalization
  - `openai-responses:` + `OPENAI_DRAFT_MODEL` fallback
- reconcile edge case:
  - unclassified issue도 `review-needed`와 `unclassified_issue_summary`로 집계
- xlsx edge case:
  - `draft-spec` multi-sheet requires explicit `--sheet`
  - `draft-spec` missing sheet / duplicate header fail-closed
- workflow edge case:
  - policy variation semantics auto-link

## OpenAI Adapter 메모
- 필수:
  - `OPENAI_API_KEY`
- 선택:
  - `OPENAI_BASE_URL`
  - `OPENAI_DRAFT_MODEL`
  - `OPENAI_HTTP_TIMEOUT`
  - `OPENAI_HTTP_MAX_ATTEMPTS`
- 구현:
  - Responses API 기반
  - stdlib `urllib.request`
  - transient 실패와 retryable HTTP `429/5xx`는 bounded retry 후 fail-closed
  - non-retryable HTTP `4xx`와 invalid payload는 즉시 fail-closed
  - `OPENAI_HTTP_TIMEOUT`은 numeric/positive여야 한다
  - `OPENAI_HTTP_MAX_ATTEMPTS`는 integer `1..5`여야 한다
  - 테스트 harness:
    - [tests/conftest.py](/Users/Agent/ps-workspace/migration-kit/tests/conftest.py)의 `openai_responses_harness`

## 검증 상태
- 반복 확인 명령:
  - 최초 1회: `make setup-dev`
  - 반복 검증: `make check`
- `make check`는 `.venv`와 `pytest`가 이미 준비됐다는 전제로 네트워크 없이 `compileall + pytest`만 수행
- 2026-07-19 기준 최신 결과:
  - `61 passed`
- 주의:
  - 시스템 Python은 PEP 668 외부 관리 환경
  - 로컬 `.venv` 기준 실행이 안전

## 다음 세션 시작점
1. [Next Product Cut](/Users/Agent/ps-workspace/migration-kit/docs/next-product-cut.md) 범위를 먼저 확인
2. adapter/provider 확장 검토가 필요하면 [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)만 추가로 확인
3. OpenAI-compatible endpoint 연결 작업이면 [openai-compatible-provider-guide.md](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)를 같이 확인
4. 구현과 [README.md](/Users/Agent/ps-workspace/migration-kit/README.md), [Roadmap](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md) 서술 차이 확인
5. 새 작업 전 `make check`

## 빠른 명령
```bash
make setup-dev
make check
./.venv/bin/python -m migration_kit.cli --help
```
