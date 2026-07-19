# Migration Kit Roadmap

## 목적
이 문서는 현재 저장소의 공식 진행 상태와 남은 후속 작업을 짧게 유지하는 상태 문서다.

제품 계약은 [mvp-spec.md](/Users/Agent/ps-workspace/migration-kit/docs/mvp-spec.md), [cli-contract.md](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md), [implementation-plan.md](/Users/Agent/ps-workspace/migration-kit/docs/implementation-plan.md)를 따른다.

## Product Direction
- 제품 성격:
  - `Blue Team / Red Team 기반 마이그레이션 자동화/품질 도구`
- North star:
  - 같은 입력과 같은 spec이면 같은 결과와 verdict를 재현
  - `계획 -> 검토 -> 작업 -> 검수` 루프를 정책으로 반복 실행
  - 실행보다 `판정`, `근거`, `리스크`, `보완 항목` 중심

## Snapshot
### 완료
- Phase 1. Common Delivery Harness
- Phase 2. Blue Team Core
- Phase 3. Red Team Core
- Phase 4. Optional Execution
- Phase 5. AI Assist bootstrap
- Phase 6. Hardening
- roadmap wrap-up

### 현재 focus
- optional backlog만 남기고 상태 문서 유지
- 추가 adapter/provider 검토는 [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)로 분리
- 사용자 시작점은 [getting-started.md](/Users/Agent/ps-workspace/migration-kit/docs/getting-started.md)로 고정

## Closeout
- MVP roadmap 기준 필수 구현 범위는 완료됐다.
- selected next product cut도 closeout 완료됐다.
- 최신 검증:
  - `make check`
  - 결과: `61 passed`
- 현재 상태에서 반복 가능한 baseline:
  - fixture verdict baseline
  - zero-loadable blocked baseline
  - export integrity fail-closed baseline
  - workflow policy variation baseline
  - adapter alias/env fallback baseline
  - second OpenAI adapter baseline
  - `draft-spec` xlsx fail-closed baseline
  - OpenAI env validation baseline
  - unclassified issue reconcile baseline

## Optional Backlog
- fixture 시나리오를 더 늘려 adapter edge case 회귀를 강화
- adapter/provider 확장 검토는 [adapter-provider-backlog.md](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)에서 관리
- OpenAI-compatible endpoint 운영 가이드는 [openai-compatible-provider-guide.md](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)로 분리 완료
- 운영 문서를 필요 이상으로 다시 넓히지 않고 유지
- 검증 루프는 `make setup-dev`와 `make check` 역할을 분리한 현재 구조 유지

## Risks
- Blue Team과 Red Team이 형식적으로만 분리될 위험
- verdict 규칙이 현장 기대보다 단순할 위험
- xlsx edge case 처리 비용
- report가 근거 없는 요약문으로 흐를 위험

## Related Docs
- [Getting Started](/Users/Agent/ps-workspace/migration-kit/docs/getting-started.md)
- [Context Memory](/Users/Agent/ps-workspace/migration-kit/docs/context-memory.md)
- [Next Product Cut](/Users/Agent/ps-workspace/migration-kit/docs/next-product-cut.md)
- [Adapter/Provider Backlog](/Users/Agent/ps-workspace/migration-kit/docs/adapter-provider-backlog.md)
- [OpenAI-Compatible Provider Guide](/Users/Agent/ps-workspace/migration-kit/docs/openai-compatible-provider-guide.md)
- [MVP Spec](/Users/Agent/ps-workspace/migration-kit/docs/mvp-spec.md)
- [CLI Contract](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)
- [Implementation Plan](/Users/Agent/ps-workspace/migration-kit/docs/implementation-plan.md)
- [Test Plan](/Users/Agent/ps-workspace/migration-kit/docs/test-plan.md)
