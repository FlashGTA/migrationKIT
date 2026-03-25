# Migration Kit Development Workflow

## 목적
이 문서는 `Migration Kit` 제품을 개발할 때 팀이 공통으로 따르는 내부 작업 절차를 정의한다.

이 문서는 사용자 기능 계약이 아니라, 이 저장소의 개발 운영 규칙이다.

## 원칙
- 로드맵 phase 단위로 작업한다.
- 각 phase는 `계획 -> 검토 -> 작업 -> 검수` 루프를 반복한다.
- 역할은 에이전트 관점에서 분리한다.
  - `blue-planner`
  - `red-reviewer`
  - `blue-builder`
  - `red-inspector`
- `inspect` 단계에서 `pass`가 나와도 마지막 phase가 아니면 종료하지 않고 다음 phase의 `plan`으로 넘어간다.

## 문서 역할
- [roadmap.md](/Users/Agent/ps-workspace/migration-kit/docs/roadmap.md)
  - 이 저장소의 공식 개발 로드맵
- [implementation-plan.md](/Users/Agent/ps-workspace/migration-kit/docs/implementation-plan.md)
  - 로드맵을 구현 작업 순서로 푼 실행 문서
- `workflow-state.json`
  - 현재 cycle, stage, roadmap phase 상태
- `events/*.json`
  - 단계 전환 이력

## 운영 방식
1. roadmap에서 현재 phase를 고른다.
2. `plan`에서 목표와 산출물을 정리한다.
3. `review`에서 리스크와 허점을 먼저 지적한다.
4. `work`에서 실제 코드/문서 변경을 만든다.
5. `inspect`에서 통과, 보완, 차단을 결정한다.
6. `revise`면 같은 phase 내 다음 cycle로 반복한다.
7. `pass`면 다음 roadmap phase로 진행한다.
8. 마지막 roadmap phase에서만 workflow를 완료한다.

## 도구 사용
현재 `workflow-init`, `workflow-advance`, `workflow-status`는 사용자용 제품 기능이 아니라
이 저장소 개발 루프를 추적하기 위한 내부 하네스 명령으로 사용한다.

예시:
```bash
smk --project-dir . workflow-init \
  --policy policies/delivery-loop.yaml \
  --roadmap docs/roadmap.md \
  --goal "Migration Kit 로드맵 완료까지 반복 개발" \
  --out-dir workflows/repo-delivery
```
