import csv
import json
import os
import shutil
import zipfile
from pathlib import Path

import migration_kit.draft_adapter as draft_adapter_module
import pytest
from migration_kit.cli import main
from migration_kit.validator import load_yaml_document

REPO_ROOT = Path(__file__).resolve().parents[1]


def write_workflow_policy(target_dir: Path, text: str, name: str) -> Path:
    policy_path = target_dir / "policies" / name
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(text, encoding="utf-8")
    return policy_path


def copy_policy_fixture(target_dir: Path, name: str = "delivery-loop.yaml") -> Path:
    source_path = REPO_ROOT / "policies" / name
    return write_workflow_policy(target_dir, source_path.read_text(encoding="utf-8"), name)


def initialize_test_workflow(target_dir: Path, goal: str = "workflow test") -> Path:
    copy_policy_fixture(target_dir)
    workflow_dir = target_dir / "workflows" / "delivery-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--goal",
            goal,
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0
    return workflow_dir


def advance_workflow_to_work_stage(target_dir: Path, workflow_dir: Path) -> None:
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "plan done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "review done", "--decision", "ready"]
    ) == 0


def write_xlsx_workbook(path: Path, sheets: dict[str, list[list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shared_strings: list[str] = []
    shared_index: dict[str, int] = {}

    def shared_string_id(value: str) -> int:
        if value not in shared_index:
            shared_index[value] = len(shared_strings)
            shared_strings.append(value)
        return shared_index[value]

    workbook_sheets: list[str] = []
    workbook_relationships: list[str] = []
    worksheet_files: dict[str, str] = {}

    for sheet_number, (sheet_name, rows) in enumerate(sheets.items(), start=1):
        workbook_sheets.append(
            f'<sheet name="{sheet_name}" sheetId="{sheet_number}" r:id="rId{sheet_number}"/>'
        )
        workbook_relationships.append(
            (
                f'<Relationship Id="rId{sheet_number}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{sheet_number}.xml"/>'
            )
        )

        row_xml: list[str] = []
        for row_number, row in enumerate(rows, start=1):
            cell_xml: list[str] = []
            for column_number, value in enumerate(row, start=1):
                column_name = excel_column_name(column_number)
                shared_id = shared_string_id(value)
                cell_xml.append(f'<c r="{column_name}{row_number}" t="s"><v>{shared_id}</v></c>')
            row_xml.append(f'<row r="{row_number}">{"".join(cell_xml)}</row>')

        worksheet_files[f"xl/worksheets/sheet{sheet_number}.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_xml)}</sheetData>'
            "</worksheet>"
        )

    shared_string_items = "".join(f"<si><t>{escape_xml(value)}</t></si>" for value in shared_strings)
    shared_strings_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
        f"{shared_string_items}</sst>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(workbook_sheets)}</sheets>'
        "</workbook>"
    )
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(workbook_relationships)}'
        '<Relationship Id="rIdShared" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml"/>'
        "</Relationships>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        + "".join(
            (
                f'<Override PartName="/xl/worksheets/sheet{sheet_number}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            for sheet_number in range(1, len(sheets) + 1)
        )
        + "</Types>"
    )
    package_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    with zipfile.ZipFile(path, "w") as workbook:
        workbook.writestr("[Content_Types].xml", content_types_xml)
        workbook.writestr("_rels/.rels", package_rels_xml)
        workbook.writestr("xl/workbook.xml", workbook_xml)
        workbook.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        workbook.writestr("xl/sharedStrings.xml", shared_strings_xml)
        for worksheet_path, worksheet_xml in worksheet_files.items():
            workbook.writestr(worksheet_path, worksheet_xml)


def excel_column_name(index: int) -> str:
    result = ""
    current = index
    while current > 0:
        current, remainder = divmod(current - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


def escape_xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def copy_fixture_scenario(name: str, target_dir: Path) -> Path:
    source_dir = REPO_ROOT / "fixtures" / "scenarios" / name
    scenario_dir = target_dir / "fixtures" / "scenarios" / name
    shutil.copytree(source_dir, scenario_dir)
    return scenario_dir


def run_openai_draft_spec(target_dir: Path, model: str) -> int:
    return main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--code-table",
            "refs/status-codes.csv",
            "--model",
            model,
            "--out",
            "specs/draft-mapping.yaml",
        ]
    )


def run_draft_spec_xlsx(target_dir: Path, sheet: str | None = None) -> int:
    args = [
        "--project-dir",
        str(target_dir),
        "draft-spec",
        "--source",
        "fixtures/members.xlsx",
        "--schema",
        "schemas/target-schema.yaml",
        "--out",
        "specs/draft-mapping.yaml",
    ]
    if sheet:
        args.extend(["--sheet", sheet])
    return main(args)


def test_init_creates_expected_project_files(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"

    exit_code = main(["init", str(target_dir)])
    stdout = capsys.readouterr().out

    assert exit_code == 0
    assert "run_id=init-" in stdout
    assert (target_dir / "schemas/target-schema.yaml").exists()
    assert (target_dir / "specs/mapping-spec.yaml").exists()
    assert (target_dir / "artifacts/.gitkeep").exists()
    assert (target_dir / "reports/.gitkeep").exists()


def test_init_does_not_overwrite_existing_contract_files(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    schema_path = target_dir / "schemas/target-schema.yaml"
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path.write_text("original: true\n", encoding="utf-8")

    exit_code = main(["init", str(target_dir)])

    assert exit_code == 0
    assert schema_path.read_text(encoding="utf-8") == "original: true\n"


def test_validate_spec_writes_report_for_valid_contract(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    exit_code = main(["--project-dir", str(target_dir), "validate-spec", "--spec", "specs/mapping-spec.yaml"])

    report_path = target_dir / "reports/validation-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert exit_code == 0
    assert report["is_valid"] is True
    assert report["error_count"] == 0
    assert report["spec_id"] == "members_migration"


def test_validate_spec_fails_closed_for_unknown_target_field(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs/mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace("target_field: status_code", "target_field: unknown_status"),
        encoding="utf-8",
    )

    exit_code = main(["--project-dir", str(target_dir), "validate-spec", "--spec", "specs/mapping-spec.yaml"])

    report_path = target_dir / "reports/validation-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert exit_code == 3
    assert report["is_valid"] is False
    assert any("unknown_status" in error for error in report["errors"])


def test_dry_run_creates_expected_artifacts_for_valid_csv(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )

    out_dir = target_dir / "runs/20260320-01"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert summary["loadable_row_count"] == 2
    assert summary["rejected_row_count"] == 0
    assert (out_dir / "run.json").exists()
    assert (out_dir / "load-preview.csv").exists()
    assert (out_dir / "rejects.csv").exists()
    assert (out_dir / "blue-team-evidence.json").exists()
    assert (out_dir / "red-team-review-input.json").exists()


def test_dry_run_exports_rejects_for_rule_violations(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,,UNKNOWN\n",
        encoding="utf-8",
    )

    out_dir = target_dir / "runs/20260320-02"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))
    with (out_dir / "rejects.csv").open("r", encoding="utf-8", newline="") as handle:
        reject_rows = list(csv.DictReader(handle))

    assert exit_code == 0
    assert summary["loadable_row_count"] == 1
    assert summary["rejected_row_count"] == 1
    assert summary["pii_safe_default"] is True
    assert any(row["issue_code"] == "required_missing" for row in reject_rows)
    assert any(row["issue_code"] == "rule_violation" for row in reject_rows)
    assert all(row["member_no"].startswith("redacted:") for row in reject_rows)
    assert all((not row["name"]) or row["name"].startswith("redacted:") for row in reject_rows)
    assert all((not row["source_value"]) or row["source_value"].startswith("redacted:") for row in reject_rows)


def test_dry_run_reads_xlsx_single_sheet(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs" / "mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace("path: fixtures/members.csv", "path: fixtures/members.xlsx").replace("type: csv", "type: xlsx"),
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        source_path,
        {
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Kim", "ACTIVE"],
                ["1002", "Lee", "INACTIVE"],
            ]
        },
    )

    out_dir = target_dir / "runs" / "20260320-xlsx-01"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.xlsx",
            "--sheet",
            "Members",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert summary["source_type"] == "xlsx"
    assert summary["sheet_name"] == "Members"
    assert summary["loadable_row_count"] == 2
    assert summary["rejected_row_count"] == 0


def test_dry_run_uses_spec_source_sheet_when_cli_sheet_is_omitted(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs" / "mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace("path: fixtures/members.csv", "path: fixtures/members.xlsx")
        .replace("type: csv", "type: xlsx")
        .replace("source:\n  path: fixtures/members.xlsx\n  type: xlsx\n", "source:\n  path: fixtures/members.xlsx\n  type: xlsx\n  sheet: Members\n"),
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        source_path,
        {
            "Meta": [["ignored"], ["row"]],
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Kim", "ACTIVE"],
                ["1002", "Lee", "INACTIVE"],
            ],
        },
    )

    out_dir = target_dir / "runs" / "20260320-xlsx-spec-sheet"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.xlsx",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert summary["source_type"] == "xlsx"
    assert summary["sheet_name"] == "Members"
    assert summary["loadable_row_count"] == 2


def test_dry_run_xlsx_fails_for_missing_sheet(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs" / "mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace("path: fixtures/members.csv", "path: fixtures/members.xlsx").replace("type: csv", "type: xlsx"),
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        source_path,
        {
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Kim", "ACTIVE"],
            ]
        },
    )

    out_dir = target_dir / "runs" / "20260320-xlsx-02"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.xlsx",
            "--sheet",
            "MissingSheet",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert exit_code == 4
    assert summary["status"] == "failed"
    assert summary["source_type"] == "xlsx"
    assert summary["issue_count"] == 1


def test_dry_run_xlsx_fails_for_duplicate_headers(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs" / "mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace("path: fixtures/members.csv", "path: fixtures/members.xlsx").replace("type: csv", "type: xlsx"),
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        source_path,
        {
            "Members": [
                ["member_no", "name", "name"],
                ["1001", "Kim", "ACTIVE"],
            ]
        },
    )

    out_dir = target_dir / "runs" / "20260320-xlsx-duplicate-header"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.xlsx",
            "--sheet",
            "Members",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(out_dir),
        ]
    )

    summary = json.loads((out_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert exit_code == 4
    assert summary["status"] == "failed"
    assert summary["source_type"] == "xlsx"


def test_export_load_requires_approved_spec(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n",
        encoding="utf-8",
    )
    run_dir = target_dir / "runs/20260320-03"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0

    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "export-load",
            "--run",
            str(run_dir),
            "--format",
            "csv",
            "--out",
            str(target_dir / "artifacts" / "load.csv"),
        ]
    )

    assert exit_code == 8


def test_approve_export_and_reconcile_complete_end_to_end(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )

    approve_code = main(
        [
            "--project-dir",
            str(target_dir),
            "approve-spec",
            "--spec",
            "specs/mapping-spec.yaml",
            "--approver",
            "lead01",
            "--note",
            "reviewed",
        ]
    )
    assert approve_code == 0

    run_dir = target_dir / "runs/20260320-04"
    dry_run_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    )
    assert dry_run_code == 0

    artifact_path = target_dir / "artifacts" / "load-20260320-04.csv"
    export_code = main(
        [
            "--project-dir",
            str(target_dir),
            "export-load",
            "--run",
            str(run_dir),
            "--format",
            "csv",
            "--out",
            str(artifact_path),
        ]
    )
    assert export_code == 0

    report_path = target_dir / "reports" / "sign-off-20260320-04.md"
    reconcile_code = main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    )
    assert reconcile_code == 0

    export_summary = json.loads((run_dir / "export-load-summary.json").read_text(encoding="utf-8"))
    reconciliation_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))
    approved_spec = (target_dir / "specs" / "mapping-spec.yaml").read_text(encoding="utf-8")
    report_text = report_path.read_text(encoding="utf-8")

    assert artifact_path.exists()
    assert export_summary["loadable_row_count"] == 2
    assert export_summary["artifact_row_count"] == 2
    assert export_summary["artifact_header"] == ["member_id", "full_name", "status_code"]
    assert export_summary["artifact_sha256"]
    assert export_summary["artifact_size_bytes"] > 0
    assert export_summary["pii_safe_default"] is True
    assert reconciliation_summary["loadable_row_count"] == 2
    assert reconciliation_summary["rejected_row_count"] == 0
    assert reconciliation_summary["verdict"] == "go"
    assert reconciliation_summary["blocker_issue_summary"] == {}
    assert reconciliation_summary["review_issue_summary"] == {}
    assert reconciliation_summary["export_artifact_summary"]["artifact_path"] == str(artifact_path)
    assert reconciliation_summary["export_artifact_summary"]["artifact_sha256"] == export_summary["artifact_sha256"]
    assert reconciliation_summary["verdict_factors"][0]["code"] == "counts_consistent"
    assert "다음 실행 단계" in reconciliation_summary["recommended_next_action"]
    assert reconciliation_summary["pii_safe_default"] is True
    assert "status: approved" in approved_spec
    assert "approver_id: lead01" in approved_spec
    assert report_path.exists()
    assert "## Decision" in report_text
    assert "## Evidence Artifacts" in report_text
    assert "## Export Artifact Summary" in report_text
    assert "## Field Issue Summary" in report_text
    assert "## Top Rejected Rows" in report_text
    assert "## Sample Review Evidence" in report_text
    assert "## Recommended Actions" in report_text
    assert "pii_safe_default: true" in report_text
    assert export_summary["artifact_sha256"] in report_text


def test_reconcile_returns_review_needed_when_rejects_exist(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,,UNKNOWN\n",
        encoding="utf-8",
    )
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "approve-spec",
            "--spec",
            "specs/mapping-spec.yaml",
            "--approver",
            "lead01",
            "--note",
            "reviewed",
        ]
    ) == 0

    run_dir = target_dir / "runs/20260320-05"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0

    report_path = target_dir / "reports" / "sign-off-20260320-05.md"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    reconciliation_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert reconciliation_summary["verdict"] == "review-needed"
    assert reconciliation_summary["blocker_issue_summary"] == {}
    assert reconciliation_summary["review_issue_summary"]["required_missing"] == 1
    assert reconciliation_summary["review_issue_summary"]["rule_violation"] == 1
    assert "재검수" in reconciliation_summary["recommended_next_action"]
    assert reconciliation_summary["remediation_summary"]


def test_reconcile_blocks_for_unknown_code_policy(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    spec_path = target_dir / "specs" / "mapping-spec.yaml"
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(
        spec_text.replace(
            "  - target_field: status_code\n    source_column: status\n    transform: copy\n",
            "  - target_field: status_code\n    source_column: status\n    transform: code_map\n    params:\n      mapping:\n        ACTIVE: ACTIVE\n        INACTIVE: INACTIVE\n",
        ),
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,UNKNOWN\n",
        encoding="utf-8",
    )
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "approve-spec",
            "--spec",
            "specs/mapping-spec.yaml",
            "--approver",
            "lead01",
            "--note",
            "reviewed",
        ]
    ) == 0

    run_dir = target_dir / "runs" / "20260321-unknown-code"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0

    report_path = target_dir / "reports" / "sign-off-20260321-unknown-code.md"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    reconciliation_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert reconciliation_summary["verdict"] == "blocked"
    assert reconciliation_summary["blocker_issue_summary"]["unknown_code"] == 1
    assert reconciliation_summary["review_issue_summary"]["required_missing"] == 1
    assert reconciliation_summary["review_issue_summary"]["rule_violation"] == 1
    assert any(factor["code"] == "unknown_code" for factor in reconciliation_summary["verdict_factors"])
    assert "진행을 중단" in reconciliation_summary["recommended_next_action"]


def test_reconcile_tracks_unclassified_issue_summary(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,,INACTIVE\n",
        encoding="utf-8",
    )
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "approve-spec",
            "--spec",
            "specs/mapping-spec.yaml",
            "--approver",
            "lead01",
            "--note",
            "reviewed",
        ]
    ) == 0

    run_dir = target_dir / "runs" / "20260411-unclassified-issue"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0

    rejects_path = run_dir / "rejects.csv"
    with rejects_path.open("r", encoding="utf-8", newline="") as handle:
        reject_rows = list(csv.DictReader(handle))

    assert len(reject_rows) == 1
    reject_rows[0]["issue_code"] = "custom_policy_flag"
    reject_rows[0]["message"] = "custom policy requires manual review"

    with rejects_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(reject_rows[0].keys()))
        writer.writeheader()
        writer.writerows(reject_rows)

    report_path = target_dir / "reports" / "sign-off-20260411-unclassified-issue.md"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    reconciliation_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert reconciliation_summary["verdict"] == "review-needed"
    assert reconciliation_summary["blocker_issue_summary"] == {}
    assert reconciliation_summary["review_issue_summary"] == {}
    assert reconciliation_summary["unclassified_issue_summary"] == {"custom_policy_flag": 1}
    assert reconciliation_summary["field_issue_summary"]["full_name"]["custom_policy_flag"] == 1
    assert any(
        factor["category"] == "unclassified_issue" and factor["code"] == "custom_policy_flag"
        for factor in reconciliation_summary["verdict_factors"]
    )
    assert "custom_policy_flag" in reconciliation_summary["recommended_next_action"]


def test_dry_run_auto_advances_workflow_from_work_to_inspect(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    workflow_dir = initialize_test_workflow(target_dir, goal="auto-link dry-run")
    advance_workflow_to_work_stage(target_dir, workflow_dir)

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )

    run_dir = target_dir / "runs" / "20260321-auto-work"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
            "--workflow",
            str(workflow_dir),
        ]
    )

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert state["current_stage_id"] == "inspect"
    assert state["last_decision"] == "ready"
    assert state["history"][-1]["stage_id"] == "work"


def test_reconcile_auto_advances_workflow_to_revise(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    workflow_dir = initialize_test_workflow(target_dir, goal="auto-link reconcile revise")
    advance_workflow_to_work_stage(target_dir, workflow_dir)

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,,UNKNOWN\n",
        encoding="utf-8",
    )

    run_dir = target_dir / "runs" / "20260321-auto-revise"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
            "--workflow",
            str(workflow_dir),
        ]
    ) == 0

    report_path = target_dir / "reports" / "sign-off-auto-revise.md"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
            "--workflow",
            str(workflow_dir),
        ]
    )

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert state["current_stage_id"] == "plan"
    assert state["current_cycle"] == 2
    assert state["last_decision"] == "revise"


def test_reconcile_auto_advances_workflow_to_pass_and_complete(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    workflow_dir = initialize_test_workflow(target_dir, goal="auto-link reconcile pass")
    advance_workflow_to_work_stage(target_dir, workflow_dir)

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )

    run_dir = target_dir / "runs" / "20260321-auto-pass"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
            "--workflow",
            str(workflow_dir),
        ]
    ) == 0

    report_path = target_dir / "reports" / "sign-off-auto-pass.md"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
            "--workflow",
            str(workflow_dir),
        ]
    )

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert state["status"] == "completed"
    assert state["last_decision"] == "pass"


def test_workflow_init_creates_policy_driven_state(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir)

    workflow_dir = target_dir / "workflows" / "delivery-loop"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--goal",
            "공통 절차를 따라 Blue/Red delivery를 반복한다",
            "--out-dir",
            str(workflow_dir),
        ]
    )

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert state["current_cycle"] == 1
    assert state["current_stage_id"] == "plan"
    assert state["status"] == "active"


def test_workflow_init_with_roadmap_tracks_current_phase(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir)

    roadmap_path = target_dir / "docs" / "roadmap.md"
    roadmap_path.parent.mkdir(parents=True, exist_ok=True)
    roadmap_path.write_text(
        """# Demo Roadmap

## Phase 1. Common Delivery Harness
- item

완료 기준:
- loop can start

## Phase 2. Blue Team Core
- item

완료 기준:
- blue core works
""",
        encoding="utf-8",
    )

    workflow_dir = target_dir / "workflows" / "delivery-loop"
    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--roadmap",
            "docs/roadmap.md",
            "--goal",
            "로드맵 phase를 끝까지 반복한다",
            "--out-dir",
            str(workflow_dir),
        ]
    )

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert state["roadmap"]["phase_index"] == 0
    assert state["roadmap"]["phases"][0]["id"] == "phase-01"
    assert state["roadmap"]["phases"][1]["id"] == "phase-02"


def test_workflow_advance_loops_back_after_inspect_revise(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir)

    workflow_dir = target_dir / "workflows" / "delivery-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--goal",
            "loop test",
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "plan done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "review done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "work done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "inspect requests revise", "--decision", "revise"]
    ) == 0

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert state["current_cycle"] == 2
    assert state["current_stage_id"] == "plan"
    assert state["status"] == "active"


def test_workflow_advance_pass_moves_to_next_roadmap_phase_until_final_completion(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir)

    roadmap_path = target_dir / "docs" / "roadmap.md"
    roadmap_path.parent.mkdir(parents=True, exist_ok=True)
    roadmap_path.write_text(
        """# Demo Roadmap

## Phase 1. Common Delivery Harness
완료 기준:
- phase one done

## Phase 2. Red Team Core
완료 기준:
- phase two done
""",
        encoding="utf-8",
    )

    workflow_dir = target_dir / "workflows" / "delivery-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--roadmap",
            "docs/roadmap.md",
            "--goal",
            "roadmap completion loop",
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "plan 1", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "review 1", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "work 1", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "inspect phase 1", "--decision", "pass"]
    ) == 0

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "active"
    assert state["current_cycle"] == 2
    assert state["current_stage_id"] == "plan"
    assert state["roadmap"]["phase_index"] == 1

    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "plan 2", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "review 2", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "work 2", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "inspect phase 2", "--decision", "pass"]
    ) == 0

    final_state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))
    assert final_state["status"] == "completed"
    assert final_state["current_cycle"] == 2
    assert final_state["roadmap"]["phase_index"] == 1


def test_workflow_advance_completes_after_inspect_pass(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir)

    workflow_dir = target_dir / "workflows" / "delivery-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/delivery-loop.yaml",
            "--goal",
            "complete test",
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "plan done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "review done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "work done", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "inspect passed", "--decision", "pass"]
    ) == 0

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert state["status"] == "completed"
    assert state["current_cycle"] == 1


def test_workflow_policy_variation_uses_semantic_phase_completion_stage(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir, "variation-loop.yaml")

    roadmap_path = target_dir / "docs" / "roadmap.md"
    roadmap_path.parent.mkdir(parents=True, exist_ok=True)
    roadmap_path.write_text(
        """# Demo Roadmap

## Phase 1. Build
완료 기준:
- finish phase one

## Phase 2. Audit
완료 기준:
- finish phase two
""",
        encoding="utf-8",
    )

    workflow_dir = target_dir / "workflows" / "variation-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/variation-loop.yaml",
            "--roadmap",
            "docs/roadmap.md",
            "--goal",
            "variation workflow",
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "blueprint", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "scrub", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "execute", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "audit", "--decision", "accepted"]
    ) == 0

    state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))

    assert state["status"] == "active"
    assert state["current_cycle"] == 2
    assert state["current_stage_id"] == "blueprint"
    assert state["roadmap"]["phase_index"] == 1


def test_workflow_auto_link_supports_policy_variation_semantics(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0
    copy_policy_fixture(target_dir, "variation-loop.yaml")

    workflow_dir = target_dir / "workflows" / "variation-loop"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "workflow-init",
            "--policy",
            "policies/variation-loop.yaml",
            "--goal",
            "variation auto-link",
            "--out-dir",
            str(workflow_dir),
        ]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "blueprint", "--decision", "ready"]
    ) == 0
    assert main(
        ["--project-dir", str(target_dir), "workflow-advance", "--workflow", str(workflow_dir), "--summary", "scrub", "--decision", "ready"]
    ) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )
    run_dir = target_dir / "runs" / "variation"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
            "--workflow",
            str(workflow_dir),
        ]
    ) == 0

    state_after_dry_run = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))
    assert state_after_dry_run["current_stage_id"] == "audit"

    report_path = target_dir / "reports" / "variation.md"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
            "--workflow",
            str(workflow_dir),
        ]
    ) == 0

    final_state = json.loads((workflow_dir / "workflow-state.json").read_text(encoding="utf-8"))
    assert final_state["status"] == "completed"
    assert final_state["last_decision"] == "accepted"


def test_draft_spec_generates_valid_spec_and_evidence_with_code_table(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
        encoding="utf-8",
    )

    code_table_path = target_dir / "refs" / "status-codes.csv"
    code_table_path.parent.mkdir(parents=True, exist_ok=True)
    code_table_path.write_text(
        "field,source,target\nstatus_code,ACTIVE_OLD,ACTIVE\nstatus_code,INACTIVE_OLD,INACTIVE\n",
        encoding="utf-8",
    )

    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--code-table",
            "refs/status-codes.csv",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "validate-spec", "--spec", "specs/draft-mapping.yaml"]
    ) == 0

    draft_spec = load_yaml_document(draft_spec_path)
    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))

    assert draft_spec["source"]["path"] == "fixtures/members.csv"
    assert draft_spec["source"]["type"] == "csv"
    assert [mapping["transform"] for mapping in draft_spec["mappings"]] == ["copy", "copy", "code_map"]
    assert draft_spec["mappings"][2]["params"]["mapping"] == {
        "ACTIVE_OLD": "ACTIVE",
        "INACTIVE_OLD": "INACTIVE",
    }
    assert {"field": "status_code", "type": "allowed_values", "params": {"values": ["ACTIVE", "INACTIVE"]}} in draft_spec["rules"]
    assert evidence["adapter_id"] == "heuristic-bootstrap"
    assert evidence["pii_safe_default"] is True
    assert evidence["model_label"] == "heuristic-bootstrap"
    assert evidence["model_resolution_source"] == "default"
    assert evidence["suggestion_count"] == 3
    assert evidence["unmatched_field_count"] == 0
    first_suggestion = evidence["suggestions"][0]
    assert first_suggestion["evidence_samples"]
    assert all(sample.startswith("redacted:") for sample in first_suggestion["evidence_samples"])


def test_draft_spec_records_unmatched_optional_field_in_evidence(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    schema_path = target_dir / "schemas" / "target-schema.yaml"
    schema_path.write_text(
        """schema_id: members_target_v1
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
  - name: audit_comment
    type: text
    required: false
""",
        encoding="utf-8",
    )

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name\n1001,Alice\n1002,Bob\n",
        encoding="utf-8",
    )

    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "validate-spec", "--spec", "specs/draft-mapping.yaml"]
    ) == 0

    draft_spec = load_yaml_document(draft_spec_path)
    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    unmatched = next(item for item in evidence["suggestions"] if item["field_name"] == "audit_comment")

    assert [mapping["target_field"] for mapping in draft_spec["mappings"]] == ["member_id", "full_name"]
    assert evidence["pii_safe_default"] is True
    assert evidence["unmatched_field_count"] == 1
    assert unmatched["suggested_transform"] == "unmapped"
    assert unmatched["included_in_spec"] is False


def test_draft_spec_supports_xlsx_sheet_input(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    workbook_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        workbook_path,
        {
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Alice", "ACTIVE"],
                ["1002", "Bob", "INACTIVE"],
            ],
            "Ignored": [
                ["unused"],
                ["value"],
            ],
        },
    )

    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.xlsx",
            "--sheet",
            "Members",
            "--schema",
            "schemas/target-schema.yaml",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    ) == 0

    assert main(
        ["--project-dir", str(target_dir), "validate-spec", "--spec", "specs/draft-mapping.yaml"]
    ) == 0

    draft_spec = load_yaml_document(draft_spec_path)
    assert draft_spec["source"]["type"] == "xlsx"
    assert draft_spec["source"]["sheet"] == "Members"


def test_draft_spec_xlsx_fails_when_multiple_sheets_and_sheet_is_omitted(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    workbook_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        workbook_path,
        {
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Alice", "ACTIVE"],
            ],
            "Ignored": [
                ["unused"],
                ["value"],
            ],
        },
    )

    exit_code = run_draft_spec_xlsx(target_dir)
    stdout = capsys.readouterr().out

    assert exit_code == 4
    assert "multiple sheets" in stdout
    assert "provide --sheet" in stdout


def test_draft_spec_xlsx_fails_for_missing_sheet(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    workbook_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        workbook_path,
        {
            "Members": [
                ["member_no", "name", "status"],
                ["1001", "Alice", "ACTIVE"],
            ]
        },
    )

    exit_code = run_draft_spec_xlsx(target_dir, "MissingSheet")
    stdout = capsys.readouterr().out

    assert exit_code == 4
    assert "MissingSheet" in stdout
    assert "available sheets" in stdout


def test_draft_spec_xlsx_fails_for_duplicate_headers(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    workbook_path = target_dir / "fixtures" / "members.xlsx"
    write_xlsx_workbook(
        workbook_path,
        {
            "Members": [
                ["member_no", "name", "name"],
                ["1001", "Alice", "ACTIVE"],
            ]
        },
    )

    exit_code = run_draft_spec_xlsx(target_dir, "Members")
    stdout = capsys.readouterr().out

    assert exit_code == 4
    assert "duplicate headers" in stdout


def test_draft_spec_accepts_explicit_heuristic_adapter_name(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE\n1002,Bob,INACTIVE\n",
        encoding="utf-8",
    )

    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--model",
            "heuristic-bootstrap",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    ) == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "heuristic-bootstrap"
    assert evidence["requested_model"] == "heuristic-bootstrap"
    assert evidence["model_resolution_source"] == "requested"


def test_draft_spec_accepts_heuristic_alias_name(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE\n1002,Bob,INACTIVE\n",
        encoding="utf-8",
    )

    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--model",
            "local-heuristic",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    ) == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "heuristic-bootstrap"
    assert evidence["model_label"] == "heuristic-bootstrap"
    assert evidence["requested_model"] == "local-heuristic"
    assert evidence["model_resolution_source"] == "requested"


def test_draft_spec_fails_for_unknown_adapter_name(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--model",
            "remote-gpt-x",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    )
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert "unknown draft adapter" in stdout
    assert "heuristic-bootstrap" in stdout
    assert "local-heuristic->heuristic-bootstrap" in stdout
    assert "openai-chat-completions" in stdout
    assert "openai-chat->openai-chat-completions" in stdout


def test_register_draft_adapter_rejects_conflicting_duplicate_handler() -> None:
    adapter_id = "unit-test-adapter"
    original_handler = draft_adapter_module._ADAPTERS.pop(adapter_id, None)

    def handler_one(context: object) -> object:
        return context

    def handler_two(context: object) -> object:
        return context

    try:
        draft_adapter_module.register_draft_adapter(adapter_id, handler_one)
        with pytest.raises(draft_adapter_module.DraftAdapterError, match="already registered"):
            draft_adapter_module.register_draft_adapter(adapter_id, handler_two)
    finally:
        draft_adapter_module._ADAPTERS.pop(adapter_id, None)
        if original_handler is not None:
            draft_adapter_module._ADAPTERS[adapter_id] = original_handler


def test_draft_spec_supports_openai_responses_adapter_with_stubbed_request(tmp_path: Path, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.stub_request_field_hints(model_name="gpt-5.2")
    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"

    assert run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2") == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "openai-responses"
    assert evidence["model_label"] == "gpt-5.2"
    assert evidence["requested_model"] == "openai-responses:gpt-5.2"
    assert evidence["model_resolution_source"] == "requested"


def test_draft_spec_openai_adapter_retries_transient_failure(tmp_path: Path, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key", OPENAI_HTTP_MAX_ATTEMPTS="2")
    calls = {"count": 0}

    def fake_send(request: object, timeout_seconds: float) -> object:
        calls["count"] += 1
        if calls["count"] == 1:
            raise openai_responses_harness.network_error("temporary network error")
        return openai_responses_harness.success_payload()

    openai_responses_harness.stub_send(fake_send)

    assert run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2") == 0

    assert calls["count"] == 2


def test_draft_spec_openai_adapter_requires_model_name_or_env(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE\n",
        encoding="utf-8",
    )

    previous_model = os.environ.pop("OPENAI_DRAFT_MODEL", None)
    try:
        exit_code = main(
            [
                "--project-dir",
                str(target_dir),
                "draft-spec",
                "--source",
                "fixtures/members.csv",
                "--schema",
                "schemas/target-schema.yaml",
                "--model",
                "openai-responses",
                "--out",
                "specs/draft-mapping.yaml",
            ]
        )
    finally:
        if previous_model is not None:
            os.environ["OPENAI_DRAFT_MODEL"] = previous_model
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert "OPENAI_DRAFT_MODEL" in stdout


@pytest.mark.parametrize(
    ("raw_timeout", "expected_message"),
    [
        ("abc", "OPENAI_HTTP_TIMEOUT must be numeric"),
        ("0", "OPENAI_HTTP_TIMEOUT must be greater than zero"),
    ],
)
def test_draft_spec_openai_adapter_validates_timeout_env(
    tmp_path: Path,
    capsys,
    openai_responses_harness,
    raw_timeout: str,
    expected_message: str,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key", OPENAI_HTTP_TIMEOUT=raw_timeout)

    exit_code = run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2")
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert expected_message in stdout


@pytest.mark.parametrize(
    ("raw_attempts", "expected_message"),
    [
        ("abc", "OPENAI_HTTP_MAX_ATTEMPTS must be an integer"),
        ("0", "OPENAI_HTTP_MAX_ATTEMPTS must be between 1 and 5"),
        ("6", "OPENAI_HTTP_MAX_ATTEMPTS must be between 1 and 5"),
    ],
)
def test_draft_spec_openai_adapter_validates_max_attempts_env(
    tmp_path: Path,
    capsys,
    openai_responses_harness,
    raw_attempts: str,
    expected_message: str,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key", OPENAI_HTTP_MAX_ATTEMPTS=raw_attempts)

    exit_code = run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2")
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert expected_message in stdout


def test_draft_spec_openai_adapter_uses_env_model_when_suffix_is_empty(tmp_path: Path, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_DRAFT_MODEL="gpt-5.2")
    openai_responses_harness.stub_request_field_hints(model_name="gpt-5.2")
    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"

    assert run_openai_draft_spec(target_dir, "openai-responses:") == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "openai-responses"
    assert evidence["model_label"] == "gpt-5.2"
    assert evidence["requested_model"] == "openai-responses:"
    assert evidence["model_resolution_source"] == "env-fallback"


def test_draft_spec_openai_adapter_fails_closed_for_invalid_json_payload(tmp_path: Path, capsys, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key")

    def fake_send(request: object, timeout_seconds: float) -> object:
        return {"output_text": "not-json"}

    openai_responses_harness.stub_send(fake_send)
    exit_code = run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2")

    stdout = capsys.readouterr().out
    assert exit_code == 10
    assert "valid JSON" in stdout


def test_draft_spec_openai_adapter_fails_closed_when_output_text_is_missing(tmp_path: Path, capsys, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key")

    def fake_send(request: object, timeout_seconds: float) -> object:
        return {"output": [{"content": [{"type": "message", "text": "ignored"}]}]}

    openai_responses_harness.stub_send(fake_send)
    exit_code = run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2")

    stdout = capsys.readouterr().out
    assert exit_code == 10
    assert "output_text" in stdout


@pytest.mark.parametrize(
    ("status_code", "reason"),
    [
        (429, "Too Many Requests"),
        (500, "Internal Server Error"),
    ],
)
def test_draft_spec_openai_adapter_retries_retryable_http_error(
    tmp_path: Path,
    openai_responses_harness,
    status_code: int,
    reason: str,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key", OPENAI_HTTP_MAX_ATTEMPTS="2")
    calls = {"count": 0}

    def fake_send(request: object, timeout_seconds: float) -> object:
        calls["count"] += 1
        if calls["count"] == 1:
            raise openai_responses_harness.http_error(status_code, '{"error":"retryable"}', reason)
        return openai_responses_harness.success_payload()

    openai_responses_harness.stub_send(fake_send)

    assert run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2") == 0

    assert calls["count"] == 2


def test_draft_spec_openai_adapter_fails_closed_for_non_retryable_http_error(
    tmp_path: Path,
    capsys,
    openai_responses_harness,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key")

    def fake_send(request: object, timeout_seconds: float) -> object:
        raise openai_responses_harness.http_error(400, '{"error":"bad request"}', "Bad Request")

    openai_responses_harness.stub_send(fake_send)
    exit_code = run_openai_draft_spec(target_dir, "openai-responses:gpt-5.2")

    stdout = capsys.readouterr().out
    assert exit_code == 10
    assert "400" in stdout
    assert "bad request" in stdout


def test_draft_spec_supports_openai_chat_completions_adapter_with_stubbed_request(
    tmp_path: Path,
    openai_responses_harness,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.stub_chat_request_field_hints(model_name="gpt-5.2")
    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"

    assert run_openai_draft_spec(target_dir, "openai-chat-completions:gpt-5.2") == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "openai-chat-completions"
    assert evidence["model_label"] == "gpt-5.2"
    assert evidence["requested_model"] == "openai-chat-completions:gpt-5.2"
    assert evidence["model_resolution_source"] == "requested"


def test_draft_spec_accepts_openai_chat_alias_name(tmp_path: Path, openai_responses_harness) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n1002,Bob,INACTIVE_OLD\n",
    )
    openai_responses_harness.stub_chat_request_field_hints(model_name="gpt-5.2")
    draft_spec_path = target_dir / "specs" / "draft-mapping.yaml"

    assert run_openai_draft_spec(target_dir, "openai-chat:gpt-5.2") == 0

    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))
    assert evidence["adapter_id"] == "openai-chat-completions"
    assert evidence["model_label"] == "gpt-5.2"
    assert evidence["requested_model"] == "openai-chat:gpt-5.2"
    assert evidence["model_resolution_source"] == "requested"


def test_draft_spec_openai_chat_completions_fails_closed_when_message_content_is_missing(
    tmp_path: Path,
    capsys,
    openai_responses_harness,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY="test-key")

    def fake_send(request: object, timeout_seconds: float) -> object:
        return {"choices": [{"message": {"content": ""}}]}

    openai_responses_harness.stub_chat_send(fake_send)
    exit_code = run_openai_draft_spec(target_dir, "openai-chat-completions:gpt-5.2")

    stdout = capsys.readouterr().out
    assert exit_code == 10
    assert "message content" in stdout


def test_draft_spec_openai_chat_completions_requires_api_key(
    tmp_path: Path,
    capsys,
    openai_responses_harness,
) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    openai_responses_harness.prepare_members_inputs(
        target_dir,
        "member_no,name,status\n1001,Alice,ACTIVE_OLD\n",
    )
    openai_responses_harness.set_env(OPENAI_API_KEY=None)

    exit_code = run_openai_draft_spec(target_dir, "openai-chat-completions:gpt-5.2")
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert "OPENAI_API_KEY" in stdout
    assert "openai-chat-completions" in stdout


def test_reconcile_fails_closed_when_export_artifact_is_tampered(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures/members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Kim,ACTIVE\n1002,Lee,INACTIVE\n",
        encoding="utf-8",
    )
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "approve-spec",
            "--spec",
            "specs/mapping-spec.yaml",
            "--approver",
            "lead01",
            "--note",
            "reviewed",
        ]
    ) == 0
    run_dir = target_dir / "runs" / "tampered"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/members.csv",
            "--spec",
            "specs/mapping-spec.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    artifact_path = target_dir / "artifacts" / "tampered-load.csv"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "export-load",
            "--run",
            str(run_dir),
            "--format",
            "csv",
            "--out",
            str(artifact_path),
        ]
    ) == 0

    artifact_path.write_text(
        artifact_path.read_text(encoding="utf-8") + "9999,Injected,ACTIVE\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(target_dir / "reports" / "tampered.md"),
        ]
    )
    stdout = capsys.readouterr().out

    assert exit_code == 7
    assert "checksum" in stdout or "row count" in stdout or "size" in stdout


def test_repository_fixture_members_e2e_matches_expected_outcome(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = copy_fixture_scenario("members", target_dir)
    expected = load_yaml_document(scenario_dir / "expected-outcome.yaml")

    run_dir = target_dir / "runs" / "members"
    report_path = target_dir / "reports" / "members-sign-off.md"
    export_path = target_dir / "artifacts" / "members-load.csv"

    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "fixtures/scenarios/members/spec-approved.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/scenarios/members/source.csv",
            "--spec",
            "fixtures/scenarios/members/spec-approved.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "export-load",
            "--run",
            str(run_dir),
            "--format",
            "csv",
            "--out",
            str(export_path),
        ]
    ) == 0

    dry_run_summary = json.loads((run_dir / "dry-run-summary.json").read_text(encoding="utf-8"))
    reconcile_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert dry_run_summary["source_row_count"] == expected["dry_run"]["source_row_count"]
    assert dry_run_summary["loadable_row_count"] == expected["dry_run"]["loadable_row_count"]
    assert dry_run_summary["rejected_row_count"] == expected["dry_run"]["rejected_row_count"]
    assert dry_run_summary["issue_count"] == expected["dry_run"]["issue_count"]
    assert reconcile_summary["verdict"] == expected["reconcile"]["verdict"]
    assert reconcile_summary["rule_summary"] == expected["reconcile"]["rule_summary"]
    assert reconcile_summary["blocker_issue_summary"] == expected["reconcile"]["blocker_issue_summary"]
    assert reconcile_summary["review_issue_summary"] == expected["reconcile"]["review_issue_summary"]
    assert reconcile_summary["field_issue_summary"] == {}
    assert reconcile_summary["top_row_issue_summary"] == []
    assert reconcile_summary["sample_issues"] == []
    assert export_path.read_text(encoding="utf-8").count("\n") == 4


def test_repository_fixture_members_review_needed_e2e_matches_expected_outcome(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = copy_fixture_scenario("members-review-needed", target_dir)
    expected = load_yaml_document(scenario_dir / "expected-outcome.yaml")

    run_dir = target_dir / "runs" / "members-review-needed"
    report_path = target_dir / "reports" / "members-review-needed-sign-off.md"

    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "fixtures/scenarios/members-review-needed/spec-approved.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/scenarios/members-review-needed/source.csv",
            "--spec",
            "fixtures/scenarios/members-review-needed/spec-approved.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    dry_run_summary = json.loads((run_dir / "dry-run-summary.json").read_text(encoding="utf-8"))
    reconcile_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert dry_run_summary["source_row_count"] == expected["dry_run"]["source_row_count"]
    assert dry_run_summary["loadable_row_count"] == expected["dry_run"]["loadable_row_count"]
    assert dry_run_summary["rejected_row_count"] == expected["dry_run"]["rejected_row_count"]
    assert dry_run_summary["issue_count"] == expected["dry_run"]["issue_count"]
    assert reconcile_summary["verdict"] == expected["reconcile"]["verdict"]
    assert reconcile_summary["rule_summary"] == expected["reconcile"]["rule_summary"]
    assert reconcile_summary["blocker_issue_summary"] == expected["reconcile"]["blocker_issue_summary"]
    assert reconcile_summary["review_issue_summary"] == expected["reconcile"]["review_issue_summary"]
    assert reconcile_summary["field_issue_summary"]["full_name"]["required_missing"] == 1
    assert reconcile_summary["field_issue_summary"]["status_code"]["rule_violation"] == 1
    assert reconcile_summary["top_row_issue_summary"][0]["row_number"] == 3
    assert reconcile_summary["top_row_issue_summary"][0]["issue_count"] == 2
    assert len(reconcile_summary["sample_issues"]) == 2
    assert all(
        (not sample["source_value"]) or sample["source_value"].startswith("redacted:")
        for sample in reconcile_summary["sample_issues"]
    )


def test_repository_fixture_members_zero_loadable_e2e_matches_expected_outcome(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = copy_fixture_scenario("members-zero-loadable", target_dir)
    expected = load_yaml_document(scenario_dir / "expected-outcome.yaml")

    run_dir = target_dir / "runs" / "members-zero-loadable"
    report_path = target_dir / "reports" / "members-zero-loadable-sign-off.md"

    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "fixtures/scenarios/members-zero-loadable/spec-approved.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/scenarios/members-zero-loadable/source.csv",
            "--spec",
            "fixtures/scenarios/members-zero-loadable/spec-approved.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    dry_run_summary = json.loads((run_dir / "dry-run-summary.json").read_text(encoding="utf-8"))
    reconcile_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert dry_run_summary["source_row_count"] == expected["dry_run"]["source_row_count"]
    assert dry_run_summary["loadable_row_count"] == expected["dry_run"]["loadable_row_count"]
    assert dry_run_summary["rejected_row_count"] == expected["dry_run"]["rejected_row_count"]
    assert dry_run_summary["issue_count"] == expected["dry_run"]["issue_count"]
    assert reconcile_summary["verdict"] == expected["reconcile"]["verdict"]
    assert reconcile_summary["rule_summary"] == expected["reconcile"]["rule_summary"]
    assert reconcile_summary["blocker_issue_summary"] == expected["reconcile"]["blocker_issue_summary"]
    assert reconcile_summary["review_issue_summary"] == expected["reconcile"]["review_issue_summary"]
    assert any(
        factor["category"] == "loadable_rows" and factor["code"] == "zero_remaining"
        for factor in reconcile_summary["verdict_factors"]
    )
    assert "reject 원인" in reconcile_summary["recommended_next_action"]


def test_repository_fixture_members_export_integrity_fails_closed_on_tampered_artifact(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = copy_fixture_scenario("members-export-integrity", target_dir)
    expected = load_yaml_document(scenario_dir / "expected-outcome.yaml")

    run_dir = target_dir / "runs" / "members-export-integrity"
    export_path = target_dir / "artifacts" / "members-export-integrity-load.csv"
    report_path = target_dir / "reports" / "members-export-integrity.md"

    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "fixtures/scenarios/members-export-integrity/spec-approved.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/scenarios/members-export-integrity/source.csv",
            "--spec",
            "fixtures/scenarios/members-export-integrity/spec-approved.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "export-load",
            "--run",
            str(run_dir),
            "--format",
            "csv",
            "--out",
            str(export_path),
        ]
    ) == 0

    artifact_text = export_path.read_text(encoding="utf-8")
    export_path.write_text(artifact_text.replace("Alice Kim", "Alice Lim"), encoding="utf-8")

    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    )
    stdout = capsys.readouterr().out
    dry_run_summary = json.loads((run_dir / "dry-run-summary.json").read_text(encoding="utf-8"))

    assert dry_run_summary["source_row_count"] == expected["dry_run"]["source_row_count"]
    assert dry_run_summary["loadable_row_count"] == expected["dry_run"]["loadable_row_count"]
    assert dry_run_summary["rejected_row_count"] == expected["dry_run"]["rejected_row_count"]
    assert dry_run_summary["issue_count"] == expected["dry_run"]["issue_count"]
    assert exit_code == expected["tamper_reconcile"]["exit_code"]
    assert expected["tamper_reconcile"]["error_contains"] in stdout


def test_repository_fixture_applications_e2e_matches_expected_outcome(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    scenario_dir = copy_fixture_scenario("applications", target_dir)
    expected = load_yaml_document(scenario_dir / "expected-outcome.yaml")

    run_dir = target_dir / "runs" / "applications"
    report_path = target_dir / "reports" / "applications-sign-off.md"

    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "fixtures/scenarios/applications/spec-approved.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "dry-run",
            "--source",
            "fixtures/scenarios/applications/source.csv",
            "--spec",
            "fixtures/scenarios/applications/spec-approved.yaml",
            "--out-dir",
            str(run_dir),
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "reconcile",
            "--run",
            str(run_dir),
            "--out",
            str(report_path),
        ]
    ) == 0

    dry_run_summary = json.loads((run_dir / "dry-run-summary.json").read_text(encoding="utf-8"))
    reconcile_summary = json.loads((run_dir / "reconciliation-summary.json").read_text(encoding="utf-8"))

    assert dry_run_summary["source_row_count"] == expected["dry_run"]["source_row_count"]
    assert dry_run_summary["loadable_row_count"] == expected["dry_run"]["loadable_row_count"]
    assert dry_run_summary["rejected_row_count"] == expected["dry_run"]["rejected_row_count"]
    assert dry_run_summary["issue_count"] == expected["dry_run"]["issue_count"]
    assert reconcile_summary["verdict"] == expected["reconcile"]["verdict"]
    assert reconcile_summary["rule_summary"] == expected["reconcile"]["rule_summary"]
    assert reconcile_summary["blocker_issue_summary"] == expected["reconcile"]["blocker_issue_summary"]
    assert reconcile_summary["review_issue_summary"] == expected["reconcile"]["review_issue_summary"]


def test_repository_fixture_applications_supports_draft_spec_bootstrap(tmp_path: Path) -> None:
    target_dir = tmp_path / "demo"
    target_dir.mkdir(parents=True, exist_ok=True)
    copy_fixture_scenario("applications", target_dir)

    draft_spec_path = target_dir / "specs" / "applications-draft.yaml"
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/scenarios/applications/source.csv",
            "--schema",
            "fixtures/scenarios/applications/schema.yaml",
            "--code-table",
            "fixtures/scenarios/applications/status-codes.csv",
            "--hints",
            "fixtures/scenarios/applications/draft-hints.yaml",
            "--out",
            "specs/applications-draft.yaml",
        ]
    ) == 0
    assert main(
        [
            "--project-dir",
            str(target_dir),
            "validate-spec",
            "--spec",
            "specs/applications-draft.yaml",
        ]
    ) == 0

    draft_spec = load_yaml_document(draft_spec_path)
    evidence = json.loads(draft_spec_path.with_suffix(".evidence.json").read_text(encoding="utf-8"))

    assert draft_spec["schema_ref"] == "fixtures/scenarios/applications/schema.yaml"
    assert any(mapping["transform"] == "code_map" for mapping in draft_spec["mappings"])
    assert evidence["suggestion_count"] == 4


def test_draft_spec_fails_closed_for_unsupported_hint_transform(tmp_path: Path, capsys) -> None:
    target_dir = tmp_path / "demo"
    assert main(["init", str(target_dir)]) == 0

    source_path = target_dir / "fixtures" / "members.csv"
    source_path.write_text(
        "member_no,name,status\n1001,Alice,ACTIVE\n",
        encoding="utf-8",
    )

    hints_path = target_dir / "specs" / "draft-hints.yaml"
    hints_path.write_text(
        """field_hints:
  status_code:
    transform: explode
""",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--project-dir",
            str(target_dir),
            "draft-spec",
            "--source",
            "fixtures/members.csv",
            "--schema",
            "schemas/target-schema.yaml",
            "--hints",
            "specs/draft-hints.yaml",
            "--out",
            "specs/draft-mapping.yaml",
        ]
    )
    stdout = capsys.readouterr().out

    assert exit_code == 10
    assert "unsupported transform" in stdout
