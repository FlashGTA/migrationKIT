# Migration Kit Next Product Cut

## 선택된 Cut
`draft-spec adapter expansion`을 다음 product cut으로 잡는다.

## 이유
- 현재 MVP는 `heuristic-bootstrap`과 `openai-responses`까지는 안정화됐다.
- 다음 가치 증분은 코어 dry-run/reconcile을 넓히는 것보다, Blue Team 초안 생성 표면을 더 안전하게 확장 가능한 구조로 다듬는 데 있다.
- 최근 회귀 작업으로 fixture, export integrity, workflow variation, adapter edge case baseline이 생겼기 때문에 이제 adapter 확장을 별도 cut으로 다룰 준비가 됐다.

## 목표
- adapter 추가가 가능하되 기존 deterministic core를 흔들지 않는다.
- provider별 환경/오류/증적 계약을 더 명확히 한다.
- 새 adapter를 붙여도 기존 `draft-spec` evidence와 validator 계약이 유지된다.

## 진행 상태
- 상태:
  - closeout 완료
- 완료:
  - adapter evidence metadata 공통화
  - alias / env fallback / invalid payload / retry policy 회귀 정리
  - registry duplicate guard 추가
  - `tests/conftest.py` 기반 OpenAI test harness 정리
  - `openai-chat-completions:<model-name>` adapter 추가
- 남은 결정:
  - 없음

## In Scope
- adapter contract 정리
  - provider별 필수 환경변수
  - 요청 모델 표기 규칙
  - evidence에 남길 공통 메타데이터 규격
- provider-agnostic regression 강화
  - alias
  - env fallback
  - timeout/retry
  - invalid payload fail-closed
- adapter 테스트 입력 구조 정리
  - `tests/conftest.py` 기반 stubbed response harness
  - provider별 edge case 재사용 루프 만들기
- 문서 정리
  - `cli-contract.md`
  - `test-plan.md`
  - `context-memory.md`

## Out of Scope
- 운영 DB write 확장
- 웹 UI
- 다중 파일/다중 DB 지원 확대
- AI 결과만으로 verdict를 내리는 흐름
- 무제한 provider 추가

## 첫 구현 순서
1. adapter contract와 공통 evidence 필드를 정리
2. openai-responses failure matrix를 공용 harness 기반으로 재구성
3. registry hardening과 duplicate registration guard를 고정
4. 다음 adapter 1개를 붙이고, cut closeout 여부를 결정

## 완료 기준
- adapter edge case 회귀가 provider 독립적으로 반복 가능하다.
- `draft-spec` evidence metadata가 provider별로 일관된다.
- 새 adapter 추가 시 기존 fixture와 `make check`가 그대로 통과한다.

## Open Questions
- stub fixture를 문서/테스트 어디까지 공용화할지

후속 adapter/provider 검토는 [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)로 분리해 관리한다.
