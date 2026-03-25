# Migration Kit Context Memory

## 목적
새 세션에서 현재 상태를 빠르게 복구하기 위한 최소 작업 메모다.

## 우선 읽기 순서
1. 이 문서
2. [Roadmap](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md)
3. [Next Product Cut](/Users/Agent/ps-workspace/migration-kit/docs/next-product-cut.md)
4. [MVP Spec](/Users/Agent/ps-workspace/migration-kit/docs/mvp-spec.md)
5. [CLI Contract](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)
6. [Implementation Plan](/Users/Agent/ps-workspace/migration-kit/docs/implementation-plan.md)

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

## 핵심 동작 메모
### `draft-spec`
- adapter registry 뒤에서 동작
- 지원 adapter:
  - `heuristic-bootstrap`
  - `openai-responses:<model-name>`
  - alias: `heuristic`, `local-heuristic`
- evidence:
  - `adapter_id`
  - `model_label`
  - `requested_model`
- AI 결과만으로 최종 spec을 확정하지 않고 결정론적 post-processing 수행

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
  - [members-export-integrity](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/members-export-integrity)
  - [applications](/Users/Agent/ps-workspace/migration-kit/fixtures/scenarios/applications)
- adapter edge case:
  - heuristic alias normalization
  - `openai-responses:` + `OPENAI_DRAFT_MODEL` fallback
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
  - transient 실패는 bounded retry 후 fail-closed

## 검증 상태
- 반복 확인 명령:
  - `make setup-dev`
  - `make check`
- 2026-03-25 기준 최신 결과:
  - `41 passed`
- 주의:
  - 시스템 Python은 PEP 668 외부 관리 환경
  - 로컬 `.venv` 기준 실행이 안전

## 다음 세션 시작점
1. [Next Product Cut](/Users/Agent/ps-workspace/migration-kit/docs/next-product-cut.md) 범위를 먼저 확인
2. 구현과 [README.md](/Users/Agent/ps-workspace/migration-kit/README.md), [Roadmap](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md) 서술 차이 확인
3. 새 작업 전 `make check`

## 빠른 명령
```bash
make setup-dev
make check
./.venv/bin/python -m migration_kit.cli --help
```
