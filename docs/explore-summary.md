# Explore Summary

## Topic
공공사업, 시스템 이전, 차세대 전환 프로젝트에서 발생하는 `레거시 데이터 마이그레이션`, `엑셀/CSV 기반 대량 적재`, `필드/코드 매핑`, `반복 검증과 재적재` 업무를 AI 활용 라이브러리로 줄일 수 있는지 검토.

## One-line Problem Definition
마이그레이션 프로젝트의 병목은 적재 엔진 자체보다 `엑셀/문서/기존 DB와 신규 스키마 사이의 규칙을 사람이 반복 해석하고 검증 근거를 남기는 일`이며, AI는 이 규칙 작성과 예외 분류를 줄이되 실제 실행은 결정론적으로 통제되어야 한다.

## Panel
- Mode: `Explore`
- Context: 공공/SI 데이터 마이그레이션 실무성 재검증
- Lenses:
  - Public-sector / SI Delivery Lead
  - Data Migration Architect
  - OSS Product Engineer
  - Risk / Quality Reviewer
- Rounds:
  - `Diverge`
  - `Expand`
  - `Critique`
  - `Select`

## Top 3 Candidates
### 1. Spec-Driven Migration Kit
AI가 `샘플 엑셀/CSV`, `타깃 스키마`, `코드 테이블`, `기존 매핑 문서`를 읽고 초안 규칙을 제안하고, 실제 변환과 적재는 결정론적 엔진이 수행하는 라이브러리/CLI.

왜 남았는가:
- 실무 병목인 `컬럼 매핑`, `코드 변환`, `기본값`, `유효성 검사`, `오류 분류`를 직접 줄인다.
- AI를 `초안 생성`, `설명`, `예외 분류`에 제한하고 실행은 deterministic 하게 가져갈 수 있어 리스크 통제가 가능하다.
- 라이브러리와 CLI 경계를 잡기 쉬워 OSS로 배포하기 좋다.
- 발주처 검수 관점에서 중요한 `sign-off evidence`, `재실행`, `reject export`, `적재 전후 비교`를 한 흐름으로 묶기 쉽다.

권장 v1 컷:
- 입력:
  - `xlsx/csv`
  - 타깃 테이블 스키마 정의
  - 선택적 코드 테이블/참조 데이터
- 첫 타깃:
  - `PostgreSQL` 같은 단일 DB로 제한
- 출력:
  - 매핑 스펙 `yaml/json`
  - validation report
  - dry-run preview
  - row-level error bucket
  - rerunnable import command
  - sign-off report

### 2. Migration Reconciliation Reporter
적재 전후에 건수, 키 중복, null 비율, 코드 변환, 참조 무결성, 누락/초과 건을 비교해 sign-off용 증적을 만드는 리포팅 도구.

왜 남았는가:
- 공공/SI 프로젝트에서는 `잘 들어갔다`보다 `왜 이 숫자가 맞는지 증빙`이 중요하다.
- 운영자 신뢰를 높이고 반복 검수 시간을 크게 줄일 수 있다.
- DB 적재 엔진과 독립 모듈로도 가치가 있다.

권장 v1 컷:
- source/target count diff
- key uniqueness check
- null/code distribution diff
- reject summary
- sign-off markdown/html report

### 3. Legacy Mapping Extractor
기존 SQL, 엑셀 사양서, 인터페이스 문서, 컬럼 설명을 읽어 변환 후보 규칙과 스펙 drift를 추출하는 분석 도구.

왜 남았는가:
- 초기 분석 단계에서 가장 많은 시간을 잡아먹는 일이 `문서/스크립트/엑셀을 사람이 대조해서 규칙을 적는 일`이다.
- 차세대 사업처럼 사양이 자주 바뀌는 환경에서 drift 감지 가치가 높다.
- 추천 1번 후보의 앞단 모듈로 흡수하기 좋다.

권장 v1 컷:
- schema diff summary
- candidate mapping suggestions
- code-table mismatch alerts
- ambiguous field list

## Recommended Candidate
### Spec-Driven Migration Kit

추천 이유:
- 가장 큰 반복 비용인 `스펙 해석 -> 매핑 정의 -> 검증 -> 재적재` 루프를 직접 건드린다.
- `AI가 다 넣는다`가 아니라 `AI가 스펙 초안을 만들고 사람과 규칙 엔진이 확정한다`는 구조라 공공/기업 도입에 맞다.
- `Reconciliation Reporter`, `Legacy Mapping Extractor`를 후속 모듈로 흡수할 수 있는 상위 개념이다.
- 데모 가치가 높다. 같은 엑셀 파일에 대해 `스펙 생성`, `dry-run`, `오류 행 분류`, `재실행`을 보여주면 효용이 바로 드러난다.
- 공공/SI 현장에서 실제 비용이 큰 `사양 변경 대응`, `재검수`, `설명 책임`을 제품 가치로 직접 연결할 수 있다.

추천 정의:
- AI로 매핑 후보, 변환 규칙 초안, validation 초안을 만든다.
- 사용자는 생성된 스펙을 검토/수정한다.
- 실행기는 스펙만 읽고 dry-run/import/reject export/reconciliation을 수행한다.
- 모든 단계에 `왜 이렇게 매핑했는지`와 `무엇이 실패했는지`를 로그/리포트로 남긴다.
- v1에서는 자동 write-back보다 `검토 가능한 초안 + 안전한 드라이런 + 검수용 증적`을 우선한다.

## Hold/Cut Reasons
- `Migration Reconciliation Reporter`는 가치가 높지만 단독 제품으로는 초기 임팩트가 약하다.
  - 추천 후보의 후속 모듈 또는 v1.1 범위로 두는 편이 강하다.
- `Legacy Mapping Extractor`는 초기 분석 시간을 줄여주지만, 실행/검증까지 이어지지 않으면 도입 근거가 약해질 수 있다.
  - 추천 후보의 입력 보조 기능으로 흡수하는 편이 현실적이다.
- 아래 방향은 이번 라운드에서 컷:
  - 완전 자동 DB write-back 에이전트
  - 범용 ETL 플랫폼
  - 자연어만으로 모든 매핑을 정확히 만들어준다고 주장하는 도구
  - 모든 오피스 파일 형식과 모든 DB를 v1부터 지원하는 제품
  - AI가 검토 없이 정답 매핑을 확정하는 제품

## Questions For Next Mode
1. v1 입력 형식을 어디까지 고정할 것인가:
   `xlsx/csv + schema yaml/json + optional code table`로 충분한가
2. AI 허용 구간을 어디까지로 제한할 것인가:
   `mapping suggestion`까지만 할지, `validation rule suggestion`까지 포함할지
3. 첫 데모 시나리오는 무엇이 적당한가:
   `엑셀 민원/회원/인사 데이터 -> PostgreSQL/MySQL 적재` 중 어떤 vertical 이 좋은가
4. 적재 실패와 예외 처리를 어떤 단위로 보여줄 것인가:
   행 단위 reject, 컬럼 단위 힌트, 자동 수정 제안 중 어디까지가 안전한가
5. 사용자 표면은 무엇이 맞는가:
   라이브러리 우선인지, CLI 우선인지, 검토용 얇은 UI까지 포함할지
6. sign-off 증적은 어떤 형식이 필요한가:
   markdown/html/pdf 중 무엇이 실무 결재에 가장 맞는가
7. 부분 재적재와 reject 재처리 루프를 어떤 계약으로 고정할 것인가:
   재수정 후 재검증, 부분 import, 이전 결과 비교를 어디까지 지원할 것인가
8. 코드표 drift와 사양 변경을 어떻게 다룰 것인가:
   변경 감지 리포트만 할지, 영향받는 매핑 규칙까지 추적할지
