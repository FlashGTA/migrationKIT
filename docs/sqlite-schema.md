# Migration Kit SQLite Schema

## 목적
CLI 로컬 실행의 메타데이터, row issues, report 경로를 저장하는 최소 스키마를 정의한다.

## Tables
### `source_batches`
```sql
CREATE TABLE source_batches (
  batch_id TEXT PRIMARY KEY,
  source_type TEXT NOT NULL,
  source_path TEXT NOT NULL,
  sheet_name TEXT,
  row_count INTEGER NOT NULL,
  header_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```

### `mapping_spec_versions`
```sql
CREATE TABLE mapping_spec_versions (
  spec_id TEXT NOT NULL,
  version TEXT NOT NULL,
  target_table TEXT NOT NULL,
  spec_path TEXT NOT NULL,
  schema_hash TEXT NOT NULL,
  status TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (spec_id, version)
);
```

### `spec_approvals`
```sql
CREATE TABLE spec_approvals (
  approval_id TEXT PRIMARY KEY,
  spec_id TEXT NOT NULL,
  version TEXT NOT NULL,
  approver_id TEXT NOT NULL,
  decision TEXT NOT NULL,
  decision_note TEXT,
  approved_at TEXT NOT NULL,
  FOREIGN KEY (spec_id, version) REFERENCES mapping_spec_versions(spec_id, version)
);
```

### `migration_runs`
```sql
CREATE TABLE migration_runs (
  run_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL,
  spec_id TEXT NOT NULL,
  spec_version TEXT NOT NULL,
  mode TEXT NOT NULL,
  status TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  FOREIGN KEY (batch_id) REFERENCES source_batches(batch_id),
  FOREIGN KEY (spec_id, spec_version) REFERENCES mapping_spec_versions(spec_id, version)
);
```

### `row_issues`
```sql
CREATE TABLE row_issues (
  issue_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  row_number INTEGER NOT NULL,
  field_name TEXT NOT NULL,
  issue_code TEXT NOT NULL,
  severity TEXT NOT NULL,
  source_value TEXT,
  message TEXT NOT NULL,
  FOREIGN KEY (run_id) REFERENCES migration_runs(run_id)
);
```

### `artifacts`
```sql
CREATE TABLE artifacts (
  artifact_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  artifact_type TEXT NOT NULL,
  artifact_path TEXT NOT NULL,
  row_count INTEGER,
  created_at TEXT NOT NULL,
  FOREIGN KEY (run_id) REFERENCES migration_runs(run_id)
);
```

### `audit_events`
```sql
CREATE TABLE audit_events (
  event_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  timestamp TEXT NOT NULL,
  spec_id TEXT NOT NULL,
  spec_version TEXT NOT NULL,
  batch_id TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  FOREIGN KEY (run_id) REFERENCES migration_runs(run_id)
);
```

## Indexes
```sql
CREATE INDEX idx_migration_runs_spec ON migration_runs(spec_id, spec_version);
CREATE INDEX idx_spec_approvals_spec ON spec_approvals(spec_id, version);
CREATE INDEX idx_row_issues_run ON row_issues(run_id, row_number);
CREATE INDEX idx_audit_events_run ON audit_events(run_id, timestamp);
```

## Guardrails
- v1은 business data 전체를 DB에 저장하지 않는다.
- SQLite는 메타데이터와 artifacts 경로만 저장한다.
- source 원본과 load artifact 자체는 파일 시스템에 둔다.
