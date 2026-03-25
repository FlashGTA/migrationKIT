# Migration Kit Deep Dive Panel Report

## Panel
- Product Lead
- Migration Workflow Engineer
- Security and Data Quality Engineer
- Adversarial Reviewer
- Compliance/Risk Strategist

## Clarify
- 이 제품은 범용 ETL 플랫폼이 아니라, `엑셀/CSV 기반 마이그레이션`에서 반복되는 `매핑 해석`, `검증`, `reject 처리`, `검수 증적`을 줄이는 좁은 라이브러리/CLI다.
- 1차 핵심 사용자는 두 그룹이다.
  - 수행사 또는 내부 IT의 데이터 마이그레이션 엔지니어
  - 발주처/현업과 대면하는 검수 담당자 또는 운영 리드
- 제품이 책임지는 것은 `스펙 초안 보조`, `결정론적 검증`, `dry-run`, `reject export`, `reconciliation`, `sign-off evidence`까지다.
- 제품이 책임지지 않는 것은 `업무적 정답 판정`, `법적 적합성 보장`, `AI 매핑의 정확성 보증`, `운영 DB 직접 반영의 무인 자동화`다.
- 성공 기준은 다음으로 고정한다.
  - 같은 입력과 같은 스펙이면 같은 결과를 재현할 수 있을 것
  - row-level reject와 사유를 사람이 바로 수정 가능한 형태로 내보낼 수 있을 것
  - 발주처 검수 기준에 맞는 sign-off report를 1회 실행으로 만들 수 있을 것

## Design
- 추천 v1 범위는 `xlsx/csv -> PostgreSQL` 단일 흐름이다.
- v1 코어 기능은 다음 다섯 가지로 자른다.
  - `mapping spec draft`
  - `deterministic preflight validation`
  - `dry-run with row classification`
  - `reject export and rerun package`
  - `reconciliation and sign-off report`
- AI는 아래 구간에만 허용한다.
  - 컬럼/코드 매핑 초안 제안
  - validation rule 초안 제안
  - 모호한 필드 설명 생성
- 실제 통과/실패 판단은 모두 결정론적 규칙 엔진이 한다.
- 입력 계약은 다음으로 고정한다.
  - source: 단일 `xlsx` 시트 또는 `csv`
  - target schema: `yaml`
  - optional code tables: `csv` 또는 `yaml`
  - optional mapping hints: `yaml`
- CLI 흐름은 다음으로 고정한다.
  1. `smk draft-spec`
  2. `smk validate-spec`
  3. `smk dry-run`
  4. `smk export-load`
  5. `smk reconcile`
- 결과 산출물은 사람이 검수 가능한 파일이어야 한다.
  - `mapping-spec.yaml`
  - `validation-report.json`
  - `dry-run-summary.json`
  - `rejects.csv`
  - `load-artifact.csv`
  - `sign-off-report.md`

## Attack
- 가장 위험한 실패는 `조용한 데이터 오염`이다.
  - AI가 그럴듯하게 틀린 매핑을 제안했는데 사용자가 이를 사실상 정답으로 받아들이는 경우
  - 코드표 drift나 타입 변환 오류가 누락되어 일부 행만 잘못 적재되는 경우
- 두 번째 위험은 `증적 불충분`이다.
  - 어떤 스펙 버전으로 돌렸는지, 누가 승인했는지, reject가 왜 발생했는지 설명할 수 없으면 공공/SI 현장에서 채택이 어렵다.
- v1은 반드시 fail-closed로 설계한다.
  - unknown column
  - unknown code
  - required field violation
  - unsupported transform
  - schema mismatch
- 과장하면 안 되는 주장은 다음으로 고정한다.
  - `자동으로 정확한 매핑을 보장한다`
  - `사람 검수 없이 운영 DB 이관을 안전하게 끝낸다`

## Validate
- 반드시 검증할 시나리오는 다음과 같다.
  - 헤더명이 모호하지만 샘플값과 코드표로 스펙 초안을 만드는 경우
  - required/type/code rule 위반 행이 dry-run에서 reject로 분류되는 경우
  - reject 수정 후 부분 재실행 시 이전 run과 비교 가능한 경우
  - 같은 입력과 같은 스펙으로 재실행하면 동일한 load artifact가 나오는 경우
  - reconciliation report가 source/load/reject 건수를 일관되게 설명하는 경우
- 추가 필수 검증:
  - spec version이 바뀌면 새로운 run으로 기록되는지
  - PII 컬럼이 리포트에서 과도하게 노출되지 않는지
  - unsupported transform이 침묵하지 않고 실패하는지
- v1에서 제외할 것은 다음으로 고정한다.
  - 다중 시트 엑셀 동시 처리
  - 다중 타깃 DB 지원
  - UI 기반 승인/검수 워크플로

## Decide
- 추천 v1 정의:
  - `엑셀/CSV 입력`, `타깃 스키마`, `코드표`를 받아 AI가 매핑 스펙 초안을 보조 생성하고, 결정론적 엔진이 dry-run, reject export, load artifact export, reconciliation, sign-off report까지 수행하는 CLI 우선 마이그레이션 키트
- 비목표는 다음과 같다.
  - 범용 ETL 플랫폼
  - 무인 자동 DB write-back
  - 모든 파일 형식/모든 DB 지원
  - 완전 정확한 자동 매핑 주장
- 다음 구현 우선순위는 다음과 같다.
  1. `mapping spec`과 `run artifact` 계약 고정
  2. `dry-run/reject/reconcile` 결정론적 코어 구현
  3. AI 기반 `draft-spec` 보조와 evidence 캡처 연결
