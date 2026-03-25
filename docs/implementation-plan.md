# Migration Kit Implementation Plan

## 목적
MVP를 바로 구현 가능한 순서로 쪼갠다.

재정의 이후 이 문서는 `Blue Team 계획`과 `Red Team 검수` 구현 순서를 우선한다.
공식 로드맵 기준선은 [roadmap.md](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md)이고,
이 문서는 그 로드맵을 구현 작업 단위로 풀어쓴 세부 실행 문서다.

## Phase 1. Contracts First
- `mapping-spec.yaml` 포맷 고정
- `target-schema.yaml` 포맷 고정
- `delivery-loop policy` 포맷 고정
- `roadmap.md` phase 진행 규칙 고정
- event schema, sqlite schema, CLI contract 문서 확정
- 샘플 fixture 2개 준비

완료 기준:
- 문서 계약만으로 dry-run 입력과 출력이 설명된다
- `계획 -> 검토 -> 작업 -> 검수` 루프를 상태 파일로 관리할 수 있다
- 로드맵 phase 완료 전에는 workflow가 종료되지 않고 다음 phase 계획으로 넘어간다

## Phase 2. Deterministic Core
- Blue Team source parser 구현
  - `csv`
  - `xlsx` 단일 시트
- Blue Team schema validator 구현
- Blue Team transform executor 구현
- Blue Team row classifier 구현
- Red Team blocker / warning / info 분류 모델 구현

완료 기준:
- AI 없이도 `validate-spec`와 `dry-run`이 동작한다

## Phase 3. Run Artifacts
- Blue Team evidence artifacts 생성
  - `rejects.csv`
  - `load-preview.csv`
- Red Team review artifacts 생성
  - `reconciliation-summary.json`
  - `sign-off-report.md`
  - verdict model

완료 기준:
- 동일 fixture를 두 번 돌렸을 때 같은 결과와 같은 verdict를 재현한다

## Phase 4. AI Draft Assist
- `draft-spec` 명령 추가
- field mapping evidence 저장
- confidence와 evidence sample 출력
- unsupported suggestion 차단
- 현재 bootstrap은 원격 AI 호출 없이 `heuristic-bootstrap`으로 시작하고, 이후 adapter를 붙일 수 있게 유지

완료 기준:
- AI 없이도 코어가 동작하고, AI는 초안 생성 보조로만 추가된다

## Phase 5. Hardening
- fail-closed 경로 점검
- spec versioning 강화
- rerun/partial rerun UX 정리
- PII-safe report defaults 적용
- review artifact masking baseline 적용 완료

완료 기준:
- reject 재처리와 report 생성이 반복 가능하다

## First Coding Order
1. 공통 delivery-loop policy / harness
2. Blue Team schema/spec parser
3. Blue Team deterministic validator and transform engine
4. Blue Team dry-run and row issue model
5. Red Team verdict / risk summary / reconcile
6. optional execution artifact
7. AI draft adapter

## Suggested Demo Fixtures
- 회원 데이터 엑셀 -> 회원 테이블 PostgreSQL 적재
- 코드값 변환이 필요한 민원/신청 데이터 CSV -> target table 적재

현재 저장소 baseline fixture:
- `fixtures/scenarios/members`
- `fixtures/scenarios/applications`

## Risks to Watch
- xlsx parsing edge cases
- code table drift handling
- unsupported transform explosion
- report formatting creep
- 평가 리포트가 근거 없는 요약문으로 흐를 위험
- Blue Team과 Red Team 역할이 형식적으로만 분리되고 실질적으로 같은 판단을 반복할 위험
