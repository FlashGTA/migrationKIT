# Migration Kit Event Schema

## 목적
MVP에서 각 실행의 상태와 산출물을 추적하는 최소 이벤트 계약을 고정한다.

## Principles
- 한 `run_id`는 한 번의 `validate/dry-run/export/reconcile` 흐름을 나타낸다.
- 모든 이벤트는 append-only로 기록한다.
- 사람용 report와 기계용 summary는 모두 이 이벤트 흐름에서 재구성 가능해야 한다.

## Common Fields
모든 이벤트 필수 필드:
- `event_id`
- `run_id`
- `event_type`
- `timestamp`
- `spec_id`
- `spec_version`
- `batch_id`
- `payload`

## Event Types
### `spec_drafted`
payload 필드:
- `output_spec_path`
- `evidence_path`
- `model_label`
- `suggestion_count`

### `spec_approved`
payload 필드:
- `approver_id`
- `decision`
- `decision_note`
- `approved_at`
- `spec_path`

### `spec_validated`
payload 필드:
- `is_valid`
- `error_count`
- `warning_count`
- `report_path`

### `dry_run_completed`
payload 필드:
- `source_row_count`
- `loadable_row_count`
- `rejected_row_count`
- `summary_path`
- `rejects_path`

### `load_artifact_exported`
payload 필드:
- `artifact_format`
- `artifact_path`
- `loadable_row_count`

### `reconciliation_completed`
payload 필드:
- `source_row_count`
- `loadable_row_count`
- `rejected_row_count`
- `report_path`
- `summary_path`

### `run_failed`
payload 필드:
- `stage`
- `error_code`
- `message`

## State Mapping
- `drafted`
- `approved`
- `spec_valid`
- `dry_run_done`
- `artifact_exported`
- `reconciled`
- `failed`

## Guardrails
- unknown event type 금지
- `spec_approved` 없이 `load_artifact_exported`를 만들지 않는다
- `run_failed` 뒤에는 같은 `run_id`로 성공 이벤트를 추가하지 않는다
- `spec_version` 없이 실행 이벤트를 만들지 않는다
