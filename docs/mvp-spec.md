# Migration Kit MVP Spec

## 목적
`Migration Kit`를 구현 가능한 첫 버전으로 자른다.

이 MVP는 공공/SI 데이터 이행 현장에서 반복되는 `계획 수립`, `이행 가능성 판단`, `독립 검수`, `행/필드 단위 문제 설명`, `검수 증적 생성`을 줄이는 CLI 우선 제품이다.

## One-line Definition
`xlsx/csv` 입력과 `yaml` 기반 타깃 스키마를 받아, Blue Team이 migration plan/spec를 만들고 Red Team이 이를 독립 검수해 `go / review-needed / blocked`를 판정하는 마이그레이션 자동화 키트.

## MVP Goals
- 같은 입력과 같은 스펙이면 같은 결과를 재현한다.
- AI는 초안 제안만 하고, 실제 통과/실패 판단은 결정론적 검증으로 고정한다.
- Blue Team과 Red Team의 역할이 분리된 흐름으로 동작한다.
- 결과는 `go / review-needed / blocked` 같은 사람 친화적 판정으로 요약된다.
- row-level reject와 사유를 바로 수정 가능한 파일로 내보낸다.
- sign-off report 하나로 source/load/reject 기준과 위험 요약을 설명할 수 있게 한다.
- report/evidence 기본 산출물은 PII-safe masking을 우선 적용한다.
- Red Team review artifact는 field/row/sample evidence를 포함해 바로 검수에 쓸 수 있어야 한다.
- CLI만으로 end-to-end 데모가 가능해야 한다.

## Non-goals
- 운영 DB 직접 자동 반영
- 범용 ETL/파이프라인 플랫폼
- 다중 DB/다중 파일 형식 동시 지원
- 무거운 웹 UI
- 복잡한 승인 워크플로 시스템
- AI 정확성 보장 또는 법적 준수 보장

## Target Users
- 수행사 또는 내부 IT의 데이터 마이그레이션 엔지니어
- 발주처 검수 대응을 맡는 운영 리드 또는 QA 담당자

## MVP Product Cut
### Supported Path
- source:
  - `xlsx` 단일 시트
  - `csv`
- target:
  - `PostgreSQL`
- metadata:
  - target schema `yaml`
  - optional code tables `csv|yaml`
  - optional mapping hints `yaml`

### Core Features
- `draft-spec`
  - Blue Team이 사용할 컬럼/코드 매핑 초안과 validation rule 초안을 만든다.
- `approve-spec`
  - Blue Team이 검토한 spec을 review candidate 상태로 고정한다.
- `validate-spec`
  - Blue Team 계획의 구조 무결성을 검증한다.
- `dry-run`
  - Blue Team 계획을 기준으로 실제 적재 없이 row별 결과를 `loadable` 또는 `reject`로 분류하고 Red Team 검수 근거를 수집한다.
- `export-load`
  - Red Team 검토가 통과된 경우에만 적재 가능한 결과를 보조 산출물로 내보낸다.
- `reconcile`
  - Red Team이 source/load/reject 수치와 분포를 비교해 verdict와 sign-off report를 만든다.

## Primary Flow
1. 사용자가 source file, target schema, optional code tables를 준비한다.
2. Blue Team이 `draft-spec` 또는 수동 작성으로 mapping spec 초안을 만든다.
3. Blue Team이 `validate-spec`으로 스펙 구조를 점검한다.
4. Blue Team이 `approve-spec`으로 review candidate 상태를 고정한다.
5. Blue Team이 `dry-run`으로 실행 후보와 row-level issue evidence를 만든다.
6. Red Team이 `reconcile`로 위험 요약과 최종 verdict를 만든다.
7. Blue Team이 보완이 필요한 항목을 수정한다.
8. 필요 시 같은 흐름을 반복한다.
9. Red Team이 통과시킨 경우에만 `export-load`가 적재용 artifact를 만든다.

## Core Entities
### SourceBatch
필수 필드:
- `batch_id`
- `source_type`
- `source_path`
- `sheet_name`
- `row_count`
- `header_hash`
- `created_at`

### MappingSpecVersion
필수 필드:
- `spec_id`
- `version`
- `target_table`
- `spec_path`
- `schema_hash`
- `created_by`
- `created_at`

### SpecApproval
필수 필드:
- `spec_id`
- `version`
- `approver_id`
- `decision`
- `decision_note`
- `approved_at`

### DraftEvidence
필수 필드:
- `spec_id`
- `field_name`
- `source_columns`
- `suggested_transform`
- `evidence_samples`
- `confidence`
- `model_label`
- `created_at`

### MigrationRun
필수 필드:
- `run_id`
- `batch_id`
- `spec_id`
- `spec_version`
- `mode`
- `status`
- `started_at`
- `finished_at`

### RowIssue
필수 필드:
- `run_id`
- `row_number`
- `field_name`
- `issue_code`
- `severity`
- `source_value`
- `message`

주의:
- exported review artifact에서는 `source_value`와 원천 row 값이 기본적으로 masking된다.

### LoadArtifact
필수 필드:
- `run_id`
- `artifact_path`
- `loadable_row_count`
- `rejected_row_count`
- `created_at`

권장 메타데이터:
- `artifact_sha256`
- `artifact_size_bytes`
- `artifact_row_count`
- `artifact_header`

### ReconciliationReport
필수 필드:
- `run_id`
- `source_row_count`
- `loadable_row_count`
- `rejected_row_count`
- `rule_summary`
- `report_path`
- `created_at`

## AI Boundary
- 현재 bootstrap 구현은 원격 모델 호출 없이 `heuristic-bootstrap` evidence 생성으로 시작한다.
- `draft-spec` surface는 adapter registry 뒤에 두고, 이후 원격 adapter를 추가할 수 있게 유지한다.
- 첫 원격 adapter는 `Responses API` 계열을 붙일 수 있게 contract를 유지한다.
- 원격 adapter는 bounded timeout/retry를 가지되, 결과가 불완전하면 fail-closed 한다.
- 허용:
  - Blue Team용 source column to target field suggestion
  - code mapping suggestion
  - validation rule draft
  - ambiguous field explanation
- 금지:
  - AI 결과만으로 Red Team verdict 생성
  - AI 결과만으로 reject 해소
  - AI가 운영 DB write SQL을 직접 확정

## MVP Acceptance Criteria
- `blue plan/spec -> red review/verdict` 흐름이 CLI만으로 완료된다.
- reject 사유가 row와 field 단위로 추적 가능하다.
- 동일 스펙 재실행 시 동일 결과가 나온다.
- sign-off report가 source/load/reject 수치와 verdict 근거를 일관되게 설명한다.
- unknown column, unknown code, unsupported transform은 fail-closed로 처리된다.
