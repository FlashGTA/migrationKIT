# Migration Kit Getting Started

## 목적
처음 사용하는 사람이 `무엇을 준비하고`, `어떤 순서로 실행하고`, `무엇을 확인해야 하는지`를 빠르게 이해하도록 돕는 입문 문서다.

## 이 문서가 답하는 질문
- 무엇을 준비해야 하나
- 어떤 명령을 어떤 순서로 실행해야 하나
- 결과 파일은 어디에 생기고 무엇을 보면 되나
- LLM은 어디까지 쓰고 어디서 멈춰야 하나

## 시작 전 준비물
- Python 3.11 이상
- 입력 소스 파일:
  - `csv`
  - `xlsx` 단일 시트
- target schema yaml
- 선택 입력:
  - code table `csv|yaml`
  - hints `yaml`

## 가장 짧은 실행 순서
1. 개발 환경 준비
```bash
make setup-dev
```

2. 프로젝트 디렉터리 생성
```bash
./.venv/bin/smk init ./demo
```

3. 초안 spec 만들기
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  draft-spec \
  --source fixtures/members.csv \
  --schema schemas/target-schema.yaml \
  --out specs/draft-spec.yaml
```

4. spec 검증
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  validate-spec \
  --spec specs/mapping-spec.yaml
```

5. spec 승인
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  approve-spec \
  --spec specs/mapping-spec.yaml \
  --approver lead01 \
  --note "reviewed"
```

6. dry-run 실행
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  dry-run \
  --source fixtures/members.csv \
  --spec specs/mapping-spec.yaml \
  --out-dir runs/demo-01
```

7. reconcile 실행
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  reconcile \
  --run runs/demo-01 \
  --out reports/sign-off-demo-01.md
```

8. 필요 시 export-load
```bash
./.venv/bin/smk \
  --project-dir ./demo \
  export-load \
  --run runs/demo-01 \
  --format csv \
  --out artifacts/load-demo-01.csv
```

## 명령별 역할
### `smk init`
- 기본 프로젝트 구조를 만든다
- 샘플 schema/spec 파일도 같이 만든다

### `smk draft-spec`
- 소스 파일과 target schema를 보고 mapping spec 초안을 만든다
- code table과 hints가 있으면 더 안정적인 초안을 만들 수 있다
- LLM adapter를 쓰더라도 결과는 후처리 검증을 통과해야 한다

### `smk validate-spec`
- spec 구조와 참조가 맞는지 검증한다
- unknown field, unsupported transform은 여기서 먼저 막힌다

### `smk approve-spec`
- Blue Team 기준의 검토 완료 상태를 spec에 기록한다
- approval이 없으면 후속 단계가 차단되는 경로가 있다

### `smk dry-run`
- 실제 적재 없이 row를 `loadable` 또는 `reject`로 분류한다
- 이후 Red Team 검수에 필요한 evidence를 만든다

### `smk reconcile`
- `dry-run` 결과를 바탕으로 최종 verdict를 만든다
- verdict는 다음 셋 중 하나다:
  - `go`
  - `review-needed`
  - `blocked`

### `smk export-load`
- 통과 가능한 행만 최종 적재용 artifact로 만든다
- artifact checksum, row count, header가 summary에 저장된다

## 어떤 파일을 확인해야 하나
### `draft-spec` 이후
- `specs/*.yaml`
- evidence summary json

### `dry-run` 이후
- `runs/.../dry-run-summary.json`
- `runs/.../rejects.csv`
- `runs/.../load-preview.csv`

### `reconcile` 이후
- `reports/*.md`
- machine-readable reconcile summary json

### `export-load` 이후
- `artifacts/*.csv`
- `export-load-summary.json`

## verdict 해석
### `go`
- 현재 spec과 source 기준으로 loadable/reject 분포와 근거가 허용 범위 안에 있다

### `review-needed`
- blocker는 아니지만 수정하거나 사람이 다시 봐야 하는 이슈가 있다
- `required_missing`, `rule_violation`, unclassified issue가 여기에 들어올 수 있다

### `blocked`
- approval 누락, unknown field, export integrity mismatch, zero loadable rows 같은 차단 조건이 있다

## LLM 사용 방식
### 적합한 사용
- source column 의미 추정
- target field와 source column의 초안 연결
- code mapping 초안 제안

### 부적합한 사용
- 승인 없는 spec 확정
- row 판정 우회
- Red Team verdict 생성
- unsupported transform 정당화

## 자주 보는 실패 원인
- `xlsx` 다중 시트인데 `--sheet`를 주지 않음
- spec approval 없이 후속 단계를 진행함
- target schema에 없는 field를 spec이 참조함
- adapter 이름이 잘못됨
- OpenAI adapter env 값이 빠졌거나 형식이 잘못됨

## 문서 읽는 순서
1. [README.md](/Users/Agent/ps-workspace/migration-kit/README.md)
2. 이 문서
3. [CLI Contract](/Users/Agent/ps-workspace/migration-kit/docs/cli-contract.md)
4. [MVP Spec](/Users/Agent/ps-workspace/migration-kit/docs/mvp-spec.md)
5. [Test Plan](/Users/Agent/ps-workspace/migration-kit/docs/test-plan.md)

## 반복 검증
- 최초 1회 환경 준비:
  - `make setup-dev`
- 반복 검증:
  - `make check`
