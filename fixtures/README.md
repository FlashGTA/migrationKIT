# Fixture Scenarios

이 디렉터리는 반복 가능한 회귀 검증용 고정 시나리오를 저장한다.

## Included Scenarios
- `scenarios/members`
  - 회원 CSV를 회원 테이블로 이행하는 happy path fixture
  - 기대 결과: `go`
- `scenarios/members-review-needed`
  - 회원 CSV에서 필수값 누락과 허용값 위반이 섞인 partial reject fixture
  - 기대 결과: `review-needed`
- `scenarios/members-zero-loadable`
  - blocker 없이 모든 행이 reject되어 loadable row가 0이 되는 fixture
  - 기대 결과: `blocked` by `zero_remaining`
- `scenarios/members-export-integrity`
  - 정상 export artifact 생성 후 변조 감지를 회귀 검증하는 integrity fixture
  - 기대 결과: tampered artifact on reconcile => fail-closed
- `scenarios/applications`
  - 코드값 변환과 numeric 타입 검증이 섞인 민원/신청 fixture
  - 기대 결과: `blocked`

## Scenario Layout
- `source.csv`: 원천 데이터
- `schema.yaml`: 타깃 스키마
- `spec-approved.yaml`: 승인된 mapping spec
- `expected-outcome.yaml`: dry-run / reconcile 기대 결과
- optional `status-codes.csv`, `draft-hints.yaml`: draft-spec 재사용용 보조 입력
