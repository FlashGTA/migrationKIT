# Migration Kit Redefinition Panel Report

## Panel
- Customer Perspective Agent
- Migration Domain Architect
- Product Strategist
- Adversarial Risk Reviewer

## Clarify
- 사용자의 원래 의도는 `데이터를 옮기는 도구`보다 `이 마이그레이션이 믿을 만한지 평가하는 도구`에 더 가깝다.
- 고객이 원하는 1차 산출물은 `load artifact`가 아니라 다음과 같다.
  - `go / review-needed / blocked` 판정
  - 위험 요약
  - 보완 필요 항목
  - 행/필드 단위 근거
  - 검수 가능한 보고서
- 따라서 이 프로젝트는 `Migration Executor`보다 `Migration Assessor`로 재정의하는 것이 맞다.
- 현재 구현된 `validate-spec`, `dry-run`, `reconcile`는 버릴 필요가 없다.
  - 다만 의미를 `실행 준비 단계`가 아니라 `평가 근거 생성 단계`로 바꿔야 한다.

## Design
- 추천 제품 정의:
  - `엑셀/CSV와 목표 스키마를 받아, 이행 가능성, 위험도, 누락/불일치, 행/필드별 결함, 검수 증적을 결정론적으로 평가하는 CLI/라이브러리`
- 추천 포지셔닝:
  - `마이그레이션 평가/검수 도구`
- 추천 v1 핵심 기능:
  - `validate-spec`
  - `dry-run`
  - `reconcile`
  - risk summary
  - remediation list
  - verdict generation
- 유지 가능한 기존 요소:
  - fail-closed
  - 재현성
  - 행 단위 reject 사유
  - 승인되지 않은 spec 차단
  - AI는 초안/설명 보조만 허용
- 중심에서 밀어낼 요소:
  - `export-load`
  - 실행 자동화
  - PostgreSQL 적재 자체를 제품의 주인공으로 두는 설명

## Attack
- 지금 방향을 계속 가면 제품이 `평가 도구`가 아니라 `적재 준비 도구`로 굳어진다.
- 숫자 집계와 artifact 생성에 치우치면 고객이 실제로 원하는 `판정`과 `근거`가 흐려진다.
- 반대로 평가 도구로 바꿀 때의 새 리스크는 다음과 같다.
  - 기준이 약한 허울 좋은 평가 리포트가 될 위험
  - 자동 판정에 대한 책임 문제
  - 업무 맥락 없는 형식적 평가로 끝날 위험

## Validate
- 재정의 후 v1은 다음 질문에 답해야 한다.
  - 지금 이행을 진행해도 되는가
  - 가장 위험한 blocker는 무엇인가
  - 어떤 필드/행/코드값이 문제인가
  - 무엇을 먼저 고쳐야 하는가
  - 어떤 근거로 이 판정을 내렸는가
- 평가 결과는 사람이 검수 가능한 언어로 표현되어야 한다.
  - `위험`
  - `보완 필요`
  - `승인 가능 여부`
  - `추가 확인 필요 항목`

## Decide
- 최종 권고:
  - 이 프로젝트는 `Migration Kit`라는 이름을 유지하되, 최종 제품 정의는 `Blue Team / Red Team 기반 마이그레이션 자동화 도구`로 확장하는 것이 맞다.
- 정정된 one-line description:
  - `엑셀/CSV 기반 마이그레이션을 계획하고, 독립적으로 검수·공격해, 진행 가능성과 위험을 판정하는 도구`
- 다음 문서 반영 원칙:
  - `export-load`는 부가 기능으로 후순위화
  - `reconcile`는 단순 수치 비교가 아니라 Red Team verdict와 sign-off recommendation 중심으로 재정의
  - 핵심 산출물은 `Blue Team 계획`, `Red Team 검수`, `판정`, `근거`, `리스크`, `보완 리스트`, `검수 보고서`
