# Migration Kit Blue/Red Review Summary

## 목적
전문가 검토와 재평가를 거쳐 이 프로젝트의 최종 방향을 `평가 전용 도구`가 아니라 `Blue Team / Red Team 마이그레이션 자동화 도구`로 정리한다.

## 결론
- 이 프로젝트는 단순 `실행 도구`가 아니다.
- 이 프로젝트는 단순 `평가 도구`도 아니다.
- 가장 맞는 정의는 다음이다.
  - `마이그레이션 계획을 만들고(Blue Team), 그 계획을 독립적으로 공격·검수하고(Red Team), 최종적으로 진행 여부를 판정하는 도구`

## 왜 이 구조가 맞는가
- 실행 도구만으로 가면 품질과 검수 근거가 약해진다.
- 평가 도구만으로 가면 실제 마이그레이션 자동화 가치가 줄어든다.
- 실무에서는 원래 `설계하는 사람`과 `검수하는 사람`이 분리될수록 품질이 올라간다.
- 따라서 제품도 같은 구조를 가져야 한다.

## Blue Team 역할
- source/schema 분석
- mapping spec 초안 생성
- validation rule 설계
- dry-run 준비
- 실행 후보안과 수정안 생성

현재 CLI에 대응되는 명령:
- `smk init`
- `smk draft-spec`
- `smk validate-spec`
- `smk approve-spec`

## Red Team 역할
- spec 공격 검토
- 누락 필드, 코드값 충돌, 약한 규칙 탐지
- 반례와 blocker 식별
- 검수 보고서 작성
- 최종 판정 생성

현재 CLI에 대응되는 명령:
- `smk dry-run`
- `smk reconcile`

## Optional Execution 역할
- Red Team 검토가 통과된 경우에만 실행 후보 산출물을 만든다.
- 즉 `export-load`는 주기능이 아니라 조건부 후속 기능이다.

현재 CLI에 대응되는 명령:
- `smk export-load`

## 핵심 산출물
- migration plan / mapping spec
- row/field 단위 issue evidence
- risk summary
- remediation list
- red-team review report
- final verdict: `go / review-needed / blocked`
- 필요 시 export artifact

## 제품 한 줄 정의
`엑셀/CSV 기반 마이그레이션을 계획하고, 독립적으로 검수·공격해, 진행 가능성과 위험을 판정하는 Blue/Red Team 자동화 도구`

## 설계 원칙
- 최종 판정은 결정론적으로 만든다.
- AI는 초안 생성과 설명 보조만 담당한다.
- 근거는 행/필드/규칙 단위로 남긴다.
- 평가 결과와 실행 결과를 분리한다.
- 고객이 보는 핵심 언어는 `리스크`, `보완 필요`, `승인 가능 여부`, `차단 사유`다.

## 제품 포지셔닝
- 내부 코드명/리포지토리명은 `Migration Kit`를 유지할 수 있다.
- 외부 설명은 `마이그레이션 평가/검수`보다 한 단계 넓은
  - `Blue/Red Team 기반 마이그레이션 자동화/품질 도구`
  로 두는 것이 가장 맞다.
