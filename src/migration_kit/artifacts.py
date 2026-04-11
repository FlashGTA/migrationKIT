from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .privacy import PII_SAFE_DEFAULT
from .validator import load_yaml_document, resolve_path, string_or_default, utc_now

BLOCKER_ISSUE_CODES = {"run_failed", "unsupported_transform", "unsupported_transform_params", "unknown_code"}
REVIEW_ISSUE_CODES = {"required_missing", "rule_violation", "type_mismatch"}


class ExportLoadCommandError(Exception):
    """Raised when export-load cannot complete."""


class SpecApprovalMissingError(Exception):
    """Raised when export-load is attempted without approved spec metadata."""


class ReconcileCommandError(Exception):
    """Raised when reconcile cannot complete."""


@dataclass(slots=True)
class ExportLoadResult:
    run_id: str
    spec_id: str
    spec_version: str
    source_row_count: int
    loadable_row_count: int
    rejected_row_count: int
    artifact_path: Path
    summary_path: Path
    artifact_format: str
    load_preview_path: Path
    spec_path: Path
    artifact_sha256: str
    artifact_size_bytes: int
    artifact_row_count: int
    artifact_header: list[str]
    pii_safe_default: bool
    exported_at: str

    def to_summary(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "artifact_format": self.artifact_format,
            "artifact_path": str(self.artifact_path),
            "summary_path": str(self.summary_path),
            "load_preview_path": str(self.load_preview_path),
            "spec_path": str(self.spec_path),
            "source_row_count": self.source_row_count,
            "loadable_row_count": self.loadable_row_count,
            "rejected_row_count": self.rejected_row_count,
            "artifact_sha256": self.artifact_sha256,
            "artifact_size_bytes": self.artifact_size_bytes,
            "artifact_row_count": self.artifact_row_count,
            "artifact_header": self.artifact_header,
            "pii_safe_default": self.pii_safe_default,
            "exported_at": self.exported_at,
        }


@dataclass(slots=True)
class ReconcileResult:
    run_id: str
    spec_id: str
    spec_version: str
    source_row_count: int
    loadable_row_count: int
    rejected_row_count: int
    report_path: Path
    summary_path: Path
    rule_summary: dict[str, int]
    blocker_issue_summary: dict[str, int]
    review_issue_summary: dict[str, int]
    unclassified_issue_summary: dict[str, int]
    field_issue_summary: dict[str, dict[str, int]]
    top_row_issue_summary: list[dict[str, object]]
    sample_issues: list[dict[str, object]]
    export_artifact_summary: dict[str, object] | None
    verdict_factors: list[dict[str, object]]
    remediation_summary: list[dict[str, object]]
    verdict: str
    verdict_reason: str
    recommended_next_action: str
    generated_at: str

    def to_summary(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "source_row_count": self.source_row_count,
            "loadable_row_count": self.loadable_row_count,
            "rejected_row_count": self.rejected_row_count,
            "rule_summary": self.rule_summary,
            "blocker_issue_summary": self.blocker_issue_summary,
            "review_issue_summary": self.review_issue_summary,
            "unclassified_issue_summary": self.unclassified_issue_summary,
            "field_issue_summary": self.field_issue_summary,
            "top_row_issue_summary": self.top_row_issue_summary,
            "sample_issues": self.sample_issues,
            "export_artifact_summary": self.export_artifact_summary,
            "verdict_factors": self.verdict_factors,
            "remediation_summary": self.remediation_summary,
            "verdict": self.verdict,
            "verdict_reason": self.verdict_reason,
            "recommended_next_action": self.recommended_next_action,
            "pii_safe_default": PII_SAFE_DEFAULT,
            "report_path": str(self.report_path),
            "summary_path": str(self.summary_path),
            "generated_at": self.generated_at,
        }


def export_load_artifact(
    project_dir: Path,
    run_dir: Path,
    artifact_format: str,
    out_path: Path,
) -> ExportLoadResult:
    resolved_project_dir = project_dir.resolve()
    resolved_run_dir = resolve_path(resolved_project_dir, run_dir)
    resolved_out_path = resolve_path(resolved_project_dir, out_path)
    run_payload = load_run_payload(resolved_run_dir)
    summary_payload = load_json_document(resolved_run_dir / "dry-run-summary.json")
    spec_payload = load_approved_spec(resolve_path(resolved_project_dir, Path(string_or_default(run_payload.get("spec_path"), ""))))

    if artifact_format != "csv":
        raise ExportLoadCommandError(f"unsupported export format '{artifact_format}'")

    load_preview_path = resolved_run_dir / "load-preview.csv"
    if not load_preview_path.exists():
        raise ExportLoadCommandError(f"load preview not found: {load_preview_path}")

    resolved_out_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_out_path.write_text(load_preview_path.read_text(encoding="utf-8"), encoding="utf-8")
    artifact_metadata = inspect_csv_artifact(resolved_out_path)

    result = ExportLoadResult(
        run_id=string_or_default(run_payload.get("run_id"), "unknown"),
        spec_id=string_or_default(spec_payload.get("spec_id"), "unknown"),
        spec_version=string_or_default(spec_payload.get("version"), "unknown"),
        source_row_count=int(summary_payload.get("source_row_count", 0)),
        loadable_row_count=int(summary_payload.get("loadable_row_count", 0)),
        rejected_row_count=int(summary_payload.get("rejected_row_count", 0)),
        artifact_path=resolved_out_path,
        summary_path=resolved_run_dir / "export-load-summary.json",
        artifact_format=artifact_format,
        load_preview_path=load_preview_path,
        spec_path=resolve_path(resolved_project_dir, Path(string_or_default(run_payload.get("spec_path"), ""))),
        artifact_sha256=artifact_metadata["sha256"],
        artifact_size_bytes=artifact_metadata["size_bytes"],
        artifact_row_count=artifact_metadata["row_count"],
        artifact_header=artifact_metadata["header"],
        pii_safe_default=PII_SAFE_DEFAULT,
        exported_at=utc_now(),
    )
    result.summary_path.write_text(json.dumps(result.to_summary(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def reconcile_run(
    project_dir: Path,
    run_dir: Path,
    report_out: Path,
) -> ReconcileResult:
    resolved_project_dir = project_dir.resolve()
    resolved_run_dir = resolve_path(resolved_project_dir, run_dir)
    resolved_report_out = resolve_path(resolved_project_dir, report_out)
    summary_payload = load_json_document(resolved_run_dir / "dry-run-summary.json")
    run_payload = load_run_payload(resolved_run_dir)

    source_row_count = int(summary_payload.get("source_row_count", 0))
    loadable_row_count = int(summary_payload.get("loadable_row_count", 0))
    rejected_row_count = int(summary_payload.get("rejected_row_count", 0))
    if source_row_count != loadable_row_count + rejected_row_count:
        raise ReconcileCommandError("source/loadable/rejected counts do not add up")

    review_artifacts = summarize_review_artifacts(resolved_run_dir / "rejects.csv")
    rule_summary = review_artifacts["rule_summary"]
    export_artifact_summary = load_optional_export_summary(resolved_run_dir)
    validate_export_artifact_summary(export_artifact_summary, loadable_row_count)
    verdict_policy = determine_verdict(
        run_payload=run_payload,
        source_row_count=source_row_count,
        loadable_row_count=loadable_row_count,
        rejected_row_count=rejected_row_count,
        rule_summary=rule_summary,
    )
    remediation_summary = build_remediation_summary(rule_summary)
    result = ReconcileResult(
        run_id=string_or_default(run_payload.get("run_id"), "unknown"),
        spec_id=string_or_default(run_payload.get("spec_id"), "unknown"),
        spec_version=string_or_default(run_payload.get("spec_version"), "unknown"),
        source_row_count=source_row_count,
        loadable_row_count=loadable_row_count,
        rejected_row_count=rejected_row_count,
        report_path=resolved_report_out,
        summary_path=resolved_run_dir / "reconciliation-summary.json",
        rule_summary=rule_summary,
        blocker_issue_summary=verdict_policy["blocker_issue_summary"],
        review_issue_summary=verdict_policy["review_issue_summary"],
        unclassified_issue_summary=verdict_policy["unclassified_issue_summary"],
        field_issue_summary=review_artifacts["field_issue_summary"],
        top_row_issue_summary=review_artifacts["top_row_issue_summary"],
        sample_issues=review_artifacts["sample_issues"],
        export_artifact_summary=export_artifact_summary,
        verdict_factors=verdict_policy["verdict_factors"],
        remediation_summary=remediation_summary,
        verdict=string_or_default(verdict_policy.get("verdict"), "blocked"),
        verdict_reason=string_or_default(verdict_policy.get("verdict_reason"), "verdict policy failed"),
        recommended_next_action=build_recommended_next_action(
            verdict=string_or_default(verdict_policy.get("verdict"), "blocked"),
            remediation_summary=remediation_summary,
        ),
        generated_at=utc_now(),
    )

    result.summary_path.write_text(json.dumps(result.to_summary(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    resolved_report_out.parent.mkdir(parents=True, exist_ok=True)
    resolved_report_out.write_text(build_sign_off_report(result, resolved_run_dir), encoding="utf-8")
    return result


def load_approved_spec(spec_path: Path) -> dict[str, object]:
    if not spec_path.exists():
        raise ExportLoadCommandError(f"spec file not found: {spec_path}")
    payload = load_yaml_document(spec_path)
    if not isinstance(payload, dict):
        raise ExportLoadCommandError("spec root must be a mapping")
    approval = payload.get("approval")
    if not isinstance(approval, dict):
        raise SpecApprovalMissingError("spec.approval must exist before export-load")
    if approval.get("required") is True and approval.get("status") != "approved":
        raise SpecApprovalMissingError("spec approval missing")
    if payload.get("status") != "approved":
        raise SpecApprovalMissingError("spec status is not approved")
    return payload


def load_run_payload(run_dir: Path) -> dict[str, object]:
    payload = load_json_document(run_dir / "run.json")
    if not isinstance(payload, dict):
        raise ExportLoadCommandError("run.json root must be an object")
    return payload


def load_json_document(path: Path) -> object:
    if not path.exists():
        raise ExportLoadCommandError(f"required artifact not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_optional_export_summary(run_dir: Path) -> dict[str, object] | None:
    export_summary_path = run_dir / "export-load-summary.json"
    if not export_summary_path.exists():
        return None
    payload = load_json_document(export_summary_path)
    if not isinstance(payload, dict):
        return None
    return payload


def validate_export_artifact_summary(
    export_summary: dict[str, object] | None,
    expected_loadable_row_count: int,
) -> None:
    if not isinstance(export_summary, dict):
        return

    artifact_path_value = export_summary.get("artifact_path")
    if not isinstance(artifact_path_value, str) or not artifact_path_value.strip():
        raise ReconcileCommandError("export artifact summary is missing artifact_path")
    artifact_path = Path(artifact_path_value)
    if not artifact_path.exists():
        raise ReconcileCommandError(f"export artifact not found: {artifact_path}")

    artifact_metadata = inspect_csv_artifact(artifact_path)
    if artifact_metadata["row_count"] != expected_loadable_row_count:
        raise ReconcileCommandError("export artifact row count does not match loadable_row_count")
    if export_summary.get("artifact_row_count") != artifact_metadata["row_count"]:
        raise ReconcileCommandError("export artifact summary row count does not match actual artifact")
    if export_summary.get("artifact_header") != artifact_metadata["header"]:
        raise ReconcileCommandError("export artifact summary header does not match actual artifact")
    if export_summary.get("artifact_sha256") != artifact_metadata["sha256"]:
        raise ReconcileCommandError("export artifact summary checksum does not match actual artifact")
    if export_summary.get("artifact_size_bytes") != artifact_metadata["size_bytes"]:
        raise ReconcileCommandError("export artifact summary size does not match actual artifact")


def inspect_csv_artifact(path: Path) -> dict[str, object]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    size_bytes = path.stat().st_size
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            header = []
            row_count = 0
        else:
            row_count = sum(1 for _ in reader)
    return {
        "sha256": digest,
        "size_bytes": size_bytes,
        "row_count": row_count,
        "header": header,
    }


def summarize_review_artifacts(rejects_path: Path) -> dict[str, object]:
    if not rejects_path.exists():
        return {
            "rule_summary": {},
            "field_issue_summary": {},
            "top_row_issue_summary": [],
            "sample_issues": [],
        }

    rule_summary: dict[str, int] = {}
    field_issue_summary: dict[str, dict[str, int]] = {}
    row_issue_summary: dict[int, dict[str, object]] = {}
    sample_issues: list[dict[str, object]] = []

    with rejects_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        source_headers = [header for header in fieldnames if header not in ISSUE_HEADERS]

        for row in reader:
            issue_code = row.get("issue_code", "") or "unknown"
            field_name = row.get("field_name", "") or "unknown"
            row_number = safe_int(row.get("row_number", "0"))

            rule_summary[issue_code] = rule_summary.get(issue_code, 0) + 1
            field_issue_summary.setdefault(field_name, {})
            field_issue_summary[field_name][issue_code] = field_issue_summary[field_name].get(issue_code, 0) + 1

            row_issue_summary.setdefault(
                row_number,
                {"row_number": row_number, "issue_count": 0, "issue_codes": set()},
            )
            row_issue_summary[row_number]["issue_count"] += 1
            row_issue_summary[row_number]["issue_codes"].add(issue_code)

            if len(sample_issues) < 5:
                sample_issues.append(
                    {
                        "row_number": row_number,
                        "field_name": field_name,
                        "issue_code": issue_code,
                        "severity": row.get("severity", ""),
                        "source_value": row.get("source_value", ""),
                        "message": row.get("message", ""),
                        "source_row_excerpt": {
                            header: row.get(header, "")
                            for header in source_headers
                            if (row.get(header, "") or "").strip()
                        },
                    }
                )

    top_row_issue_summary = [
        {
            "row_number": item["row_number"],
            "issue_count": item["issue_count"],
            "issue_codes": sorted(item["issue_codes"]),
        }
        for item in sorted(
            row_issue_summary.values(),
            key=lambda item: (-int(item["issue_count"]), int(item["row_number"])),
        )[:5]
    ]
    normalized_field_issue_summary = {
        field_name: dict(sorted(issue_counts.items()))
        for field_name, issue_counts in sorted(field_issue_summary.items())
    }
    return {
        "rule_summary": dict(sorted(rule_summary.items())),
        "field_issue_summary": normalized_field_issue_summary,
        "top_row_issue_summary": top_row_issue_summary,
        "sample_issues": sample_issues,
    }


def determine_verdict(
    run_payload: dict[str, object],
    source_row_count: int,
    loadable_row_count: int,
    rejected_row_count: int,
    rule_summary: dict[str, int],
) -> dict[str, object]:
    status = string_or_default(run_payload.get("status"), "unknown")
    blocker_issue_summary = select_issue_summary(rule_summary, BLOCKER_ISSUE_CODES)
    review_issue_summary = select_issue_summary(rule_summary, REVIEW_ISSUE_CODES)
    unclassified_issue_summary = select_issue_summary(
        rule_summary,
        set(rule_summary) - BLOCKER_ISSUE_CODES - REVIEW_ISSUE_CODES,
    )
    verdict_factors: list[dict[str, object]] = []

    if status == "failed":
        verdict_factors.append({"category": "run_status", "code": "failed", "count": 1})
        return {
            "verdict": "blocked",
            "verdict_reason": "dry-run failed before review completion",
            "blocker_issue_summary": blocker_issue_summary,
            "review_issue_summary": review_issue_summary,
            "unclassified_issue_summary": unclassified_issue_summary,
            "verdict_factors": verdict_factors,
        }

    if blocker_issue_summary:
        verdict_factors.extend(build_issue_factors("blocker_issue", blocker_issue_summary))
        return {
            "verdict": "blocked",
            "verdict_reason": f"blocking issues detected: {format_issue_counts(blocker_issue_summary)}",
            "blocker_issue_summary": blocker_issue_summary,
            "review_issue_summary": review_issue_summary,
            "unclassified_issue_summary": unclassified_issue_summary,
            "verdict_factors": verdict_factors,
        }

    if source_row_count > 0 and loadable_row_count == 0:
        verdict_factors.append({"category": "loadable_rows", "code": "zero_remaining", "count": source_row_count})
        return {
            "verdict": "blocked",
            "verdict_reason": "no loadable rows remain after Blue Team plan execution",
            "blocker_issue_summary": blocker_issue_summary,
            "review_issue_summary": review_issue_summary,
            "unclassified_issue_summary": unclassified_issue_summary,
            "verdict_factors": verdict_factors,
        }

    if rejected_row_count > 0:
        verdict_factors.extend(build_issue_factors("review_issue", review_issue_summary))
        verdict_factors.extend(build_issue_factors("unclassified_issue", unclassified_issue_summary))
        reason_summary = review_issue_summary or unclassified_issue_summary
        return {
            "verdict": "review-needed",
            "verdict_reason": f"review issues detected: {format_issue_counts(reason_summary)}",
            "blocker_issue_summary": blocker_issue_summary,
            "review_issue_summary": review_issue_summary,
            "unclassified_issue_summary": unclassified_issue_summary,
            "verdict_factors": verdict_factors,
        }

    verdict_factors.append({"category": "consistency", "code": "counts_consistent", "count": source_row_count})
    return {
        "verdict": "go",
        "verdict_reason": "no blocker or review issues detected and counts are internally consistent",
        "blocker_issue_summary": blocker_issue_summary,
        "review_issue_summary": review_issue_summary,
        "unclassified_issue_summary": unclassified_issue_summary,
        "verdict_factors": verdict_factors,
    }


def build_remediation_summary(rule_summary: dict[str, int]) -> list[dict[str, object]]:
    guidance = {
        "required_missing": "필수값 누락 행을 보완하거나 제외 기준을 명확히 정리한다.",
        "rule_violation": "허용값 규칙과 실제 코드표를 다시 맞춘다.",
        "unknown_code": "코드 매핑표를 보완하거나 원천 코드 정제를 선행한다.",
        "type_mismatch": "타입 변환 규칙 또는 원천 데이터 형식을 보정한다.",
        "unsupported_transform": "지원되는 transform으로 spec를 다시 설계한다.",
        "unsupported_transform_params": "transform 파라미터를 완전하게 채운다.",
        "run_failed": "실행 실패 원인을 먼저 제거한 뒤 재검토한다.",
    }
    remediation_items: list[dict[str, object]] = []
    for issue_code, count in sorted(rule_summary.items()):
        remediation_items.append(
            {
                "issue_code": issue_code,
                "count": count,
                "category": remediation_category(issue_code),
                "action": guidance.get(issue_code, "해당 규칙과 원천 데이터를 검토해 보완한다."),
            }
        )
    return remediation_items


def remediation_category(issue_code: str) -> str:
    if issue_code in BLOCKER_ISSUE_CODES:
        return "blocker"
    if issue_code in REVIEW_ISSUE_CODES:
        return "review"
    return "unclassified"


def select_issue_summary(rule_summary: dict[str, int], issue_codes: set[str]) -> dict[str, int]:
    return {issue_code: count for issue_code, count in sorted(rule_summary.items()) if issue_code in issue_codes}


def build_issue_factors(category: str, issue_summary: dict[str, int]) -> list[dict[str, object]]:
    return [
        {"category": category, "code": issue_code, "count": count}
        for issue_code, count in sorted(issue_summary.items())
    ]


def format_issue_counts(issue_summary: dict[str, int]) -> str:
    if not issue_summary:
        return "none"
    return ", ".join(f"{issue_code}({count})" for issue_code, count in issue_summary.items())


def build_sign_off_report(result: ReconcileResult, run_dir: Path) -> str:
    artifact_path = None
    if isinstance(result.export_artifact_summary, dict):
        artifact_path = result.export_artifact_summary.get("artifact_path")

    lines = [
        "# Sign-off Report",
        "",
        "## Decision",
        f"- verdict: {result.verdict}",
        f"- verdict_reason: {result.verdict_reason}",
        f"- recommended_next_action: {result.recommended_next_action}",
        f"- pii_safe_default: {'true' if PII_SAFE_DEFAULT else 'false'}",
        "",
        "## Run Summary",
        f"- run_id: {result.run_id}",
        f"- spec_version: {result.spec_version}",
        f"- source_row_count: {result.source_row_count}",
        f"- loadable_row_count: {result.loadable_row_count}",
        f"- rejected_row_count: {result.rejected_row_count}",
    ]
    if artifact_path:
        lines.append(f"- artifact_path: {artifact_path}")
    lines.extend(
        [
            "",
            "## Evidence Artifacts",
            f"- reconciliation_summary: {result.summary_path}",
            f"- sign_off_report: {result.report_path}",
            f"- rejects_csv: {run_dir / 'rejects.csv'}",
            f"- load_preview_csv: {run_dir / 'load-preview.csv'}",
        ]
    )
    if run_dir.joinpath("blue-team-evidence.json").exists():
        lines.append(f"- blue_team_evidence: {run_dir / 'blue-team-evidence.json'}")
    if run_dir.joinpath("red-team-review-input.json").exists():
        lines.append(f"- red_team_review_input: {run_dir / 'red-team-review-input.json'}")
    lines.extend(
        [
            "",
            "## Export Artifact Summary",
        ]
    )
    if isinstance(result.export_artifact_summary, dict):
        lines.append(f"- artifact_path: {result.export_artifact_summary.get('artifact_path', '')}")
        lines.append(f"- artifact_format: {result.export_artifact_summary.get('artifact_format', '')}")
        lines.append(f"- artifact_row_count: {result.export_artifact_summary.get('artifact_row_count', 0)}")
        lines.append(f"- artifact_size_bytes: {result.export_artifact_summary.get('artifact_size_bytes', 0)}")
        lines.append(f"- artifact_sha256: {result.export_artifact_summary.get('artifact_sha256', '')}")
    else:
        lines.append("- no export artifact recorded")
    lines.extend(
        [
            "",
            "## Rule Summary",
        ]
    )
    if result.rule_summary:
        for issue_code, count in result.rule_summary.items():
            lines.append(f"- {issue_code}: {count}")
    else:
        lines.append("- no rejects")
    lines.extend(
        [
            "",
            "## Verdict Factors",
        ]
    )
    if result.verdict_factors:
        for factor in result.verdict_factors:
            lines.append(f"- {factor['category']}: {factor['code']} ({factor['count']})")
    else:
        lines.append("- no factors recorded")
    lines.extend(
        [
            "",
            "## Blocker Summary",
        ]
    )
    if result.blocker_issue_summary:
        for issue_code, count in result.blocker_issue_summary.items():
            lines.append(f"- {issue_code}: {count}")
    else:
        lines.append("- no blocker issues")
    lines.extend(
        [
            "",
            "## Review Summary",
        ]
    )
    if result.review_issue_summary:
        for issue_code, count in result.review_issue_summary.items():
            lines.append(f"- {issue_code}: {count}")
    else:
        lines.append("- no review issues")
    lines.extend(
        [
            "",
            "## Field Issue Summary",
        ]
    )
    if result.field_issue_summary:
        for field_name, issue_counts in result.field_issue_summary.items():
            lines.append(f"- {field_name}: {format_issue_counts(issue_counts)}")
    else:
        lines.append("- no field issue summary")
    lines.extend(
        [
            "",
            "## Top Rejected Rows",
        ]
    )
    if result.top_row_issue_summary:
        for item in result.top_row_issue_summary:
            lines.append(
                f"- row {item['row_number']}: {item['issue_count']} issues [{', '.join(item['issue_codes'])}]"
            )
    else:
        lines.append("- no rejected rows")
    lines.extend(
        [
            "",
            "## Sample Review Evidence",
        ]
    )
    if result.sample_issues:
        for sample in result.sample_issues:
            lines.append(
                f"- row {sample['row_number']} / {sample['field_name']} / {sample['issue_code']}: {sample['message']}"
            )
    else:
        lines.append("- no sample issues recorded")
    lines.extend(
        [
            "",
            "## Remediation Summary",
        ]
    )
    if result.remediation_summary:
        for item in result.remediation_summary:
            lines.append(f"- {item['issue_code']} [{item['category']}] ({item['count']}): {item['action']}")
    else:
        lines.append("- no remediation needed")
    lines.extend(
        [
            "",
            "## Reconciliation Check",
            f"- source = loadable + rejected: {result.source_row_count} = {result.loadable_row_count} + {result.rejected_row_count}",
            f"- generated_at: {result.generated_at}",
            "",
            "## Recommended Actions",
        ]
    )
    if result.remediation_summary:
        for index, item in enumerate(result.remediation_summary, start=1):
            lines.append(f"{index}. [{item['category']}] {item['action']}")
    else:
        lines.append("1. 추가 보완 없이 다음 단계로 진행한다.")
    lines.append("")
    return "\n".join(lines)


def build_recommended_next_action(verdict: str, remediation_summary: list[dict[str, object]]) -> str:
    if verdict == "go":
        return "Red Team sign-off 기준으로 다음 실행 단계 또는 export 검토로 진행한다."
    if verdict == "review-needed":
        preferred_item = select_remediation_item(remediation_summary, "review")
        if preferred_item:
            return f"Blue Team이 우선 {preferred_item['issue_code']} 이슈부터 보완한 뒤 재검수한다."
        return "Blue Team이 reject 원인을 보완한 뒤 재검수한다."
    if verdict == "blocked":
        preferred_item = select_remediation_item(remediation_summary, "blocker", allow_fallback=False)
        if preferred_item:
            return f"진행을 중단하고 {preferred_item['issue_code']} blocker를 먼저 제거한다."
        return "진행을 중단하고 loadable row가 남지 않도록 reject 원인을 먼저 제거한다."
    return "판정 근거를 다시 확인한다."


def select_remediation_item(
    remediation_summary: list[dict[str, object]],
    preferred_category: str,
    allow_fallback: bool = True,
) -> dict[str, object] | None:
    for item in remediation_summary:
        if item.get("category") == preferred_category:
            return item
    if allow_fallback and remediation_summary:
        return remediation_summary[0]
    return None


def safe_int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


ISSUE_HEADERS = {"row_number", "field_name", "issue_code", "severity", "source_value", "message"}


def print_export_summary(result: ExportLoadResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"spec_version={result.spec_version}")
    print(f"source_row_count={result.source_row_count}")
    print(f"loadable_row_count={result.loadable_row_count}")
    print(f"rejected_row_count={result.rejected_row_count}")
    print(f"artifact_path={result.artifact_path}")
    print(f"artifact_row_count={result.artifact_row_count}")
    print(f"artifact_sha256={result.artifact_sha256}")
    print(f"summary_path={result.summary_path}")


def print_reconcile_summary(result: ReconcileResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"spec_version={result.spec_version}")
    print(f"source_row_count={result.source_row_count}")
    print(f"loadable_row_count={result.loadable_row_count}")
    print(f"rejected_row_count={result.rejected_row_count}")
    print(f"verdict={result.verdict}")
    print(f"verdict_reason={result.verdict_reason}")
    print(f"report_path={result.report_path}")
    print(f"summary_path={result.summary_path}")
