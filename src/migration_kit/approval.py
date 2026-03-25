from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .validator import dump_yaml_document, load_yaml_document, resolve_path, string_or_default, utc_now


class ApprovalCommandError(Exception):
    """Raised when approve-spec cannot complete safely."""


@dataclass(slots=True)
class ApprovalResult:
    run_id: str
    spec_id: str
    spec_version: str
    spec_path: Path
    report_path: Path
    approver_id: str
    decision_note: str
    approved_at: str
    status: str

    def to_report(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "spec_path": str(self.spec_path),
            "report_path": str(self.report_path),
            "approver_id": self.approver_id,
            "decision": "approved",
            "decision_note": self.decision_note,
            "approved_at": self.approved_at,
            "status": self.status,
        }


def approve_spec(
    project_dir: Path,
    spec_path: Path,
    approver_id: str,
    decision_note: str,
    run_id: str,
) -> ApprovalResult:
    resolved_project_dir = project_dir.resolve()
    resolved_spec_path = resolve_path(resolved_project_dir, spec_path)
    payload = load_yaml_document(resolved_spec_path)
    if not isinstance(payload, dict):
        raise ApprovalCommandError("spec root must be a mapping")

    approval = payload.get("approval")
    if approval is None:
        approval = {}
        payload["approval"] = approval
    if not isinstance(approval, dict):
        raise ApprovalCommandError("spec.approval must be a mapping")

    approved_at = utc_now()
    payload["status"] = "approved"
    approval["required"] = bool(approval.get("required", True))
    approval["status"] = "approved"
    approval["approver_id"] = approver_id
    approval["decision"] = "approved"
    approval["decision_note"] = decision_note
    approval["approved_at"] = approved_at

    dump_yaml_document(resolved_spec_path, payload)

    spec_id = string_or_default(payload.get("spec_id"), "unknown")
    spec_version = string_or_default(payload.get("version"), "unknown")
    report_path = resolved_project_dir / "reports" / approval_report_name(spec_id, spec_version)
    result = ApprovalResult(
        run_id=run_id,
        spec_id=spec_id,
        spec_version=spec_version,
        spec_path=resolved_spec_path,
        report_path=report_path,
        approver_id=approver_id,
        decision_note=decision_note,
        approved_at=approved_at,
        status="approved",
    )
    report_path.write_text(json.dumps(result.to_report(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def approval_report_name(spec_id: str, spec_version: str) -> str:
    return f"spec-approval-{safe_token(spec_id)}-{safe_token(spec_version)}.json"


def safe_token(value: str) -> str:
    return "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in value)


def print_approval_summary(result: ApprovalResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"spec_id={result.spec_id}")
    print(f"spec_version={result.spec_version}")
    print(f"status={result.status}")
    print(f"approver_id={result.approver_id}")
    print(f"approved_at={result.approved_at}")
    print(f"report_path={result.report_path}")
