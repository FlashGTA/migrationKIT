from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from .approval import ApprovalCommandError, approve_spec, print_approval_summary
from .artifacts import (
    ExportLoadCommandError,
    ReconcileCommandError,
    SpecApprovalMissingError,
    export_load_artifact,
    print_export_summary,
    print_reconcile_summary,
    reconcile_run,
)
from .draft_spec import (
    DraftSpecCommandError,
    generate_draft_spec,
    print_draft_spec_summary,
)
from .draft_adapter import DraftAdapterError
from .dry_run import (
    DryRunCommandError,
    SourceReadError,
    execute_dry_run,
    print_dry_run_summary,
    write_failure_artifacts,
)
from .validator import (
    ValidationCommandError,
    build_failure_result,
    print_validation_summary,
    validate_spec_file,
)
from .workflow import (
    WorkflowCommandError,
    advance_workflow,
    advance_workflow_stage,
    initialize_workflow,
    load_workflow_semantics,
    print_workflow_summary,
    workflow_status,
)

TARGET_SCHEMA_TEMPLATE = """schema_id: members_target_v1
target:
  database: postgresql
  schema: public
  table: members
fields:
  - name: member_id
    type: text
    required: true
    source_hint: member_no
  - name: full_name
    type: text
    required: true
    source_hint: name
  - name: status_code
    type: text
    required: true
constraints:
  unique_keys:
    - [member_id]
"""

MAPPING_SPEC_TEMPLATE = """spec_id: members_migration
version: v0.1.0
status: draft
target_table: public.members
schema_ref: schemas/target-schema.yaml
source:
  path: fixtures/members.csv
  type: csv
approval:
  required: true
  status: pending
mappings:
  - target_field: member_id
    source_column: member_no
    transform: copy
  - target_field: full_name
    source_column: name
    transform: copy
  - target_field: status_code
    source_column: status
    transform: copy
rules:
  - field: member_id
    type: required
  - field: full_name
    type: required
  - field: status_code
    type: allowed_values
    params:
      values:
        - ACTIVE
        - INACTIVE
"""

WORKFLOW_POLICY_TEMPLATE = """policy_id: blue-red-delivery-loop
workflow_id: common-delivery-loop
version: v0.1.0
title: Plan Review Work Inspect Loop
description: Common multi-agent policy for repeating plan-review-work-inspect delivery cycles.
stages:
  - id: plan
    name: 계획
    owner_role: blue-planner
    allowed_decisions:
      - ready
      - blocked
    required_outputs:
      - plan-summary
      - scope-update
    exit_criteria:
      - 목표와 범위를 명확히 정리한다.
      - 다음 검토에 필요한 산출물을 준비한다.
  - id: review
    name: 검토
    owner_role: red-reviewer
    allowed_decisions:
      - ready
      - revise
      - blocked
    required_outputs:
      - review-notes
      - risk-list
    exit_criteria:
      - 계획의 허점과 리스크를 지적한다.
      - 작업 가능 여부를 판단한다.
  - id: work
    name: 작업
    owner_role: blue-builder
    allowed_decisions:
      - ready
      - blocked
    required_outputs:
      - implementation-change
      - work-summary
    exit_criteria:
      - 검토 결과를 반영해 실제 변경을 만든다.
  - id: inspect
    name: 검수
    owner_role: red-inspector
    allowed_decisions:
      - pass
      - revise
      - blocked
    required_outputs:
      - inspection-summary
      - verdict
    exit_criteria:
      - 결과를 다시 확인하고 다음 루프 여부를 결정한다.
loop:
  ordered_stage_ids:
    - plan
    - review
    - work
    - inspect
  reentry_stage_id: plan
  complete_on_decisions:
    - pass
  loop_on_decisions:
    - revise
  blocked_on_decisions:
    - blocked
semantics:
  plan_stage_id: plan
  review_stage_id: review
  work_stage_id: work
  inspect_stage_id: inspect
  phase_completion_stage_id: inspect
  ready_decision: ready
  revise_decision: revise
  pass_decision: pass
  blocked_decision: blocked
"""

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="smk")
    parser.add_argument(
        "--project-dir",
        default=".",
        help="Base directory for command execution. Defaults to the current working directory.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser(
        "init",
        help="Create the baseline project layout and starter contract files.",
    )
    init_parser.add_argument(
        "name",
        nargs="?",
        help="Project directory name or path. If omitted, the current project directory is used.",
    )
    init_parser.set_defaults(handler=cmd_init)

    draft_parser = subparsers.add_parser(
        "draft-spec",
        help="Bootstrap a draft mapping spec and evidence file from source and schema.",
    )
    draft_parser.add_argument("--source", required=True, help="Path to the source csv/xlsx file.")
    draft_parser.add_argument("--schema", required=True, help="Path to the target schema yaml file.")
    draft_parser.add_argument("--out", required=True, help="Output path for the draft mapping spec yaml.")
    draft_parser.add_argument("--sheet", help="Worksheet name for xlsx input.")
    draft_parser.add_argument("--code-table", help="Optional code table csv/yaml path.")
    draft_parser.add_argument("--hints", help="Optional field hint yaml path.")
    draft_parser.add_argument("--model", help="Requested model label for future AI adapters.")
    draft_parser.set_defaults(handler=cmd_draft_spec)

    validate_parser = subparsers.add_parser(
        "validate-spec",
        help="Validate mapping spec structure and schema references.",
    )
    validate_parser.add_argument(
        "--spec",
        required=True,
        help="Path to the mapping spec file.",
    )
    validate_parser.set_defaults(handler=cmd_validate_spec)

    approve_parser = subparsers.add_parser(
        "approve-spec",
        help="Approve a reviewed mapping spec and persist approval metadata.",
    )
    approve_parser.add_argument("--spec", required=True, help="Path to the mapping spec file.")
    approve_parser.add_argument("--approver", required=True, help="Approver id.")
    approve_parser.add_argument("--note", default="", help="Approval note.")
    approve_parser.set_defaults(handler=cmd_approve_spec)

    dry_run_parser = subparsers.add_parser(
        "dry-run",
        help="Classify source rows into loadable and rejected outputs.",
    )
    dry_run_parser.add_argument("--source", required=True, help="Path to the source csv/xlsx file.")
    dry_run_parser.add_argument("--sheet", help="Worksheet name for xlsx input.")
    dry_run_parser.add_argument("--spec", required=True, help="Path to the mapping spec file.")
    dry_run_parser.add_argument("--out-dir", required=True, help="Directory for dry-run artifacts.")
    dry_run_parser.add_argument("--workflow", help="Optional internal workflow directory for auto stage advancement.")
    dry_run_parser.set_defaults(handler=cmd_dry_run)

    export_parser = subparsers.add_parser(
        "export-load",
        help="Export loadable dry-run rows into a load artifact.",
    )
    export_parser.add_argument("--run", required=True, help="Dry-run output directory.")
    export_parser.add_argument("--format", required=True, help="Artifact format. MVP supports csv only.")
    export_parser.add_argument("--out", required=True, help="Artifact output path.")
    export_parser.set_defaults(handler=cmd_export_load)

    reconcile_parser = subparsers.add_parser(
        "reconcile",
        help="Generate sign-off report and machine-readable reconciliation summary.",
    )
    reconcile_parser.add_argument("--run", required=True, help="Dry-run output directory.")
    reconcile_parser.add_argument("--out", required=True, help="Markdown sign-off report path.")
    reconcile_parser.add_argument("--workflow", help="Optional internal workflow directory for auto verdict advancement.")
    reconcile_parser.set_defaults(handler=cmd_reconcile)

    workflow_init_parser = subparsers.add_parser(
        "workflow-init",
        help="Initialize a policy-driven delivery loop workspace.",
    )
    workflow_init_parser.add_argument("--policy", required=True, help="Workflow policy yaml path.")
    workflow_init_parser.add_argument("--roadmap", help="Optional roadmap markdown path to loop until phase completion.")
    workflow_init_parser.add_argument("--goal", required=True, help="Shared goal for the loop.")
    workflow_init_parser.add_argument("--out-dir", required=True, help="Workflow state directory.")
    workflow_init_parser.set_defaults(handler=cmd_workflow_init)

    workflow_advance_parser = subparsers.add_parser(
        "workflow-advance",
        help="Advance the current stage in the delivery loop.",
    )
    workflow_advance_parser.add_argument("--workflow", required=True, help="Workflow state directory.")
    workflow_advance_parser.add_argument("--summary", required=True, help="Stage completion summary.")
    workflow_advance_parser.add_argument("--decision", help="Stage decision such as ready, revise, pass, blocked.")
    workflow_advance_parser.add_argument("--note", default="", help="Optional stage note.")
    workflow_advance_parser.add_argument(
        "--artifact",
        dest="artifacts",
        action="append",
        default=[],
        help="Artifact path or identifier produced in this stage. Repeatable.",
    )
    workflow_advance_parser.set_defaults(handler=cmd_workflow_advance)

    workflow_status_parser = subparsers.add_parser(
        "workflow-status",
        help="Show current workflow loop status.",
    )
    workflow_status_parser.add_argument("--workflow", required=True, help="Workflow state directory.")
    workflow_status_parser.set_defaults(handler=cmd_workflow_status)
    return parser


def cmd_init(args: argparse.Namespace) -> int:
    base_dir = Path(args.project_dir).expanduser()
    target_dir = (base_dir / args.name).resolve() if args.name else base_dir.resolve()
    run_id = make_run_id("init")

    created_dirs: list[Path] = []
    created_files: list[Path] = []
    skipped_files: list[Path] = []

    for relative_dir in [
        "artifacts",
        "fixtures",
        "reports",
        "schemas",
        "specs",
        "src",
        "tests",
    ]:
        directory = target_dir / relative_dir
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            created_dirs.append(directory)

    for relative_path, content in [
        ("schemas/target-schema.yaml", TARGET_SCHEMA_TEMPLATE),
        ("specs/mapping-spec.yaml", MAPPING_SPEC_TEMPLATE),
        ("artifacts/.gitkeep", ""),
        ("reports/.gitkeep", ""),
    ]:
        file_path = target_dir / relative_path
        if write_if_missing(file_path, content):
            created_files.append(file_path)
        else:
            skipped_files.append(file_path)

    print(f"run_id={run_id}")
    print(f"project_dir={target_dir}")
    print(f"created_dirs={len(created_dirs)}")
    print(f"created_files={len(created_files)}")
    if skipped_files:
        print(f"skipped_files={len(skipped_files)}")

    return 0


def cmd_draft_spec(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = generate_draft_spec(
            project_dir=project_dir,
            source_path=Path(args.source),
            sheet_name=args.sheet,
            schema_path=Path(args.schema),
            out_path=Path(args.out),
            run_id=make_run_id("draft-spec"),
            code_table_path=Path(args.code_table) if args.code_table else None,
            hints_path=Path(args.hints) if args.hints else None,
            requested_model=args.model,
        )
    except SourceReadError as exc:
        print(f"error={exc}")
        return 4
    except DraftAdapterError as exc:
        print(f"error={exc}")
        return 10
    except DraftSpecCommandError as exc:
        print(f"error={exc}")
        return 10

    print_draft_spec_summary(result)
    return 0


def cmd_validate_spec(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    spec_path = Path(args.spec)
    run_id = make_run_id("validate-spec")

    try:
        result = validate_spec_file(project_dir, spec_path, run_id)
    except ValidationCommandError as exc:
        result = build_failure_result(project_dir, spec_path, run_id, str(exc))
        print_validation_summary(result)
        return 3

    print_validation_summary(result)
    return 0 if result.is_valid else 3


def cmd_approve_spec(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    spec_path = Path(args.spec)

    try:
        validation_result = validate_spec_file(project_dir, spec_path, make_run_id("validate-spec"))
    except ValidationCommandError as exc:
        validation_result = build_failure_result(project_dir, spec_path, make_run_id("validate-spec"), str(exc))
        print_validation_summary(validation_result)
        return 3

    if not validation_result.is_valid:
        print_validation_summary(validation_result)
        return 3

    try:
        result = approve_spec(
            project_dir=project_dir,
            spec_path=spec_path,
            approver_id=args.approver,
            decision_note=args.note,
            run_id=make_run_id("approve-spec"),
        )
    except ApprovalCommandError as exc:
        print(f"error={exc}")
        return 3

    print_approval_summary(result)
    return 0


def cmd_dry_run(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    source_path = Path(args.source)
    spec_path = Path(args.spec)
    out_dir = Path(args.out_dir)
    run_id = make_run_id("dry-run")

    try:
        validation_result = validate_spec_file(project_dir, spec_path, make_run_id("validate-spec"))
    except ValidationCommandError as exc:
        validation_result = build_failure_result(project_dir, spec_path, make_run_id("validate-spec"), str(exc))
        print_validation_summary(validation_result)
        return 3
    else:
        if not validation_result.is_valid:
            print_validation_summary(validation_result)
            return 3

    try:
        result = execute_dry_run(
            project_dir=project_dir,
            source_path=source_path,
            sheet_name=args.sheet,
            spec_path=spec_path,
            out_dir=out_dir,
            run_id=run_id,
        )
    except SourceReadError as exc:
        result = write_failure_artifacts(
            project_dir=project_dir,
            out_dir=out_dir,
            run_id=run_id,
            spec_id=validation_result.spec_id,
            spec_version=validation_result.spec_version,
            spec_path=spec_path,
            source_path=source_path,
            source_type=source_path.suffix.lstrip(".").lower() or "unknown",
            message=str(exc),
        )
        if args.workflow:
            try:
                auto_advance_workflow_for_dry_run_failure(
                    project_dir=project_dir,
                    workflow_dir=Path(args.workflow),
                    result=result,
                    reason=str(exc),
                )
            except WorkflowCommandError as workflow_exc:
                print_dry_run_summary(result)
                print(f"error=workflow auto-link failed: {workflow_exc}")
                return 9
        print_dry_run_summary(result)
        return 4
    except DryRunCommandError as exc:
        result = write_failure_artifacts(
            project_dir=project_dir,
            out_dir=out_dir,
            run_id=run_id,
            spec_id=validation_result.spec_id,
            spec_version=validation_result.spec_version,
            spec_path=spec_path,
            source_path=source_path,
            source_type=source_path.suffix.lstrip(".").lower() or "unknown",
            message=str(exc),
        )
        if args.workflow:
            try:
                auto_advance_workflow_for_dry_run_failure(
                    project_dir=project_dir,
                    workflow_dir=Path(args.workflow),
                    result=result,
                    reason=str(exc),
                )
            except WorkflowCommandError as workflow_exc:
                print_dry_run_summary(result)
                print(f"error=workflow auto-link failed: {workflow_exc}")
                return 9
        print_dry_run_summary(result)
        return 5

    if args.workflow:
        try:
            auto_advance_workflow_for_dry_run(
                project_dir=project_dir,
                workflow_dir=Path(args.workflow),
                result=result,
            )
        except WorkflowCommandError as exc:
            print_dry_run_summary(result)
            print(f"error=workflow auto-link failed: {exc}")
            return 9

    print_dry_run_summary(result)
    return 0


def cmd_export_load(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = export_load_artifact(
            project_dir=project_dir,
            run_dir=Path(args.run),
            artifact_format=args.format,
            out_path=Path(args.out),
        )
    except SpecApprovalMissingError as exc:
        print(f"error={exc}")
        return 8
    except ExportLoadCommandError as exc:
        print(f"error={exc}")
        return 6

    print_export_summary(result)
    return 0


def cmd_reconcile(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = reconcile_run(
            project_dir=project_dir,
            run_dir=Path(args.run),
            report_out=Path(args.out),
        )
    except ReconcileCommandError as exc:
        print(f"error={exc}")
        return 7
    except ExportLoadCommandError as exc:
        print(f"error={exc}")
        return 7

    if args.workflow:
        try:
            auto_advance_workflow_for_reconcile(
                project_dir=project_dir,
                workflow_dir=Path(args.workflow),
                result=result,
            )
        except WorkflowCommandError as exc:
            print_reconcile_summary(result)
            print(f"error=workflow auto-link failed: {exc}")
            return 9

    print_reconcile_summary(result)
    return 0


def cmd_workflow_init(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = initialize_workflow(
            project_dir=project_dir,
            policy_path=Path(args.policy),
            goal=args.goal,
            out_dir=Path(args.out_dir),
            run_id=make_run_id("workflow-init"),
            roadmap_path=Path(args.roadmap) if args.roadmap else None,
        )
    except WorkflowCommandError as exc:
        print(f"error={exc}")
        return 3

    print_workflow_summary(result)
    return 0


def cmd_workflow_advance(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = advance_workflow(
            project_dir=project_dir,
            workflow_dir=Path(args.workflow),
            summary=args.summary,
            decision=args.decision,
            note=args.note,
            artifacts=args.artifacts,
            run_id=make_run_id("workflow-advance"),
        )
    except WorkflowCommandError as exc:
        print(f"error={exc}")
        return 3

    print_workflow_summary(result)
    return 0


def cmd_workflow_status(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser()
    try:
        result = workflow_status(
            project_dir=project_dir,
            workflow_dir=Path(args.workflow),
            run_id=make_run_id("workflow-status"),
        )
    except WorkflowCommandError as exc:
        print(f"error={exc}")
        return 3

    print_workflow_summary(result)
    return 0


def auto_advance_workflow_for_dry_run(
    project_dir: Path,
    workflow_dir: Path,
    result: object,
) -> None:
    semantics = load_workflow_semantics(project_dir=project_dir, workflow_dir=workflow_dir)
    summary = (
        f"dry-run completed run_id={result.run_id} "
        f"loadable={result.loadable_row_count} rejected={result.rejected_row_count}"
    )
    artifacts = [
        str(result.summary_path),
        str(result.blue_evidence_path),
        str(result.red_review_input_path),
    ]
    advance_workflow_stage(
        project_dir=project_dir,
        workflow_dir=workflow_dir,
        expected_stage_id=semantics["work_stage_id"],
        summary=summary,
        decision=semantics["ready_decision"],
        note=f"blue dry-run status={result.status}",
        artifacts=artifacts,
        run_id=make_run_id("workflow-advance"),
    )


def auto_advance_workflow_for_dry_run_failure(
    project_dir: Path,
    workflow_dir: Path,
    result: object,
    reason: str,
) -> None:
    semantics = load_workflow_semantics(project_dir=project_dir, workflow_dir=workflow_dir)
    summary = f"dry-run failed run_id={result.run_id}"
    artifacts = [
        str(result.summary_path),
        str(result.run_path),
    ]
    advance_workflow_stage(
        project_dir=project_dir,
        workflow_dir=workflow_dir,
        expected_stage_id=semantics["work_stage_id"],
        summary=summary,
        decision=semantics["blocked_decision"],
        note=reason,
        artifacts=artifacts,
        run_id=make_run_id("workflow-advance"),
    )


def auto_advance_workflow_for_reconcile(
    project_dir: Path,
    workflow_dir: Path,
    result: object,
) -> None:
    semantics = load_workflow_semantics(project_dir=project_dir, workflow_dir=workflow_dir)
    decision = {
        "go": semantics["pass_decision"],
        "review-needed": semantics["revise_decision"],
        "blocked": semantics["blocked_decision"],
    }.get(result.verdict)
    if decision is None:
        raise WorkflowCommandError(f"unsupported reconcile verdict for workflow auto-link: {result.verdict}")

    summary = (
        f"reconcile verdict={result.verdict} "
        f"loadable={result.loadable_row_count} rejected={result.rejected_row_count}"
    )
    artifacts = [
        str(result.summary_path),
        str(result.report_path),
    ]
    advance_workflow_stage(
        project_dir=project_dir,
        workflow_dir=workflow_dir,
        expected_stage_id=semantics["inspect_stage_id"],
        summary=summary,
        decision=decision,
        note=result.verdict_reason,
        artifacts=artifacts,
        run_id=make_run_id("workflow-advance"),
    )


def write_if_missing(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return False
    path.write_text(content, encoding="utf-8")
    return True


def make_run_id(prefix: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{timestamp}"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.handler(args)
