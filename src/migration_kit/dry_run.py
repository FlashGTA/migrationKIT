from __future__ import annotations

import csv
import hashlib
import json
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree

from .privacy import PII_SAFE_DEFAULT, redact_row, redact_text
from .validator import load_yaml_document, resolve_path, resolve_reference_path


SUPPORTED_FIELD_TYPES = {"text", "integer", "numeric", "boolean"}
XML_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pkgrel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


class SourceReadError(Exception):
    """Raised when the source file cannot be parsed."""


class DryRunCommandError(Exception):
    """Raised when dry-run execution fails after source parsing."""


@dataclass(slots=True)
class SourceBatch:
    source_path: Path
    source_type: str
    sheet_name: str | None
    headers: list[str]
    rows: list[tuple[int, dict[str, str]]]
    row_count: int
    header_hash: str
    batch_id: str


@dataclass(slots=True)
class RowIssue:
    row_number: int
    field_name: str
    issue_code: str
    severity: str
    source_value: str
    message: str
    source_row: dict[str, str]


@dataclass(slots=True)
class DryRunResult:
    run_id: str
    spec_id: str
    spec_version: str
    spec_path: Path
    out_dir: Path
    run_path: Path
    summary_path: Path
    rejects_path: Path
    load_preview_path: Path
    blue_evidence_path: Path
    red_review_input_path: Path
    batch: SourceBatch
    source_row_count: int
    loadable_row_count: int
    rejected_row_count: int
    issue_count: int
    started_at: str
    finished_at: str
    status: str

    def to_summary(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "spec_path": str(self.spec_path),
            "status": self.status,
            "source_type": self.batch.source_type,
            "source_path": str(self.batch.source_path),
            "sheet_name": self.batch.sheet_name,
            "batch_id": self.batch.batch_id,
            "header_hash": self.batch.header_hash,
            "source_row_count": self.source_row_count,
            "loadable_row_count": self.loadable_row_count,
            "rejected_row_count": self.rejected_row_count,
            "issue_count": self.issue_count,
            "pii_safe_default": PII_SAFE_DEFAULT,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "artifacts": {
                "run": str(self.run_path),
                "summary": str(self.summary_path),
                "rejects": str(self.rejects_path),
                "load_preview": str(self.load_preview_path),
                "blue_evidence": str(self.blue_evidence_path),
                "red_review_input": str(self.red_review_input_path),
            },
        }


def execute_dry_run(
    project_dir: Path,
    source_path: Path,
    sheet_name: str | None,
    spec_path: Path,
    out_dir: Path,
    run_id: str,
) -> DryRunResult:
    started_at = utc_now()
    resolved_project_dir = project_dir.resolve()
    resolved_source_path = resolve_path(resolved_project_dir, source_path)
    resolved_spec_path = resolve_path(resolved_project_dir, spec_path)
    resolved_out_dir = resolve_path(resolved_project_dir, out_dir)
    resolved_out_dir.mkdir(parents=True, exist_ok=True)

    spec = load_yaml_document(resolved_spec_path)
    if not isinstance(spec, dict):
        raise DryRunCommandError("spec root must be a mapping")

    schema_ref = spec.get("schema_ref")
    if not isinstance(schema_ref, str) or not schema_ref.strip():
        raise DryRunCommandError("spec.schema_ref must be a non-empty string")

    schema = load_yaml_document(
        resolve_reference_path(
            resolved_project_dir,
            resolved_spec_path.parent,
            Path(schema_ref),
        )
    )
    if not isinstance(schema, dict):
        raise DryRunCommandError("schema root must be a mapping")

    batch = load_source_batch(resolved_source_path, select_sheet_name(spec, sheet_name))
    field_order, schema_fields = parse_schema(schema)
    mappings = parse_mappings(spec)
    rules = parse_rules(spec)
    ensure_source_columns_exist(batch.headers, mappings)

    loadable_rows: list[dict[str, object]] = []
    issues: list[RowIssue] = []

    for row_number, source_row in batch.rows:
        transformed_row, row_issues = classify_row(source_row, row_number, schema_fields, mappings, rules)
        if row_issues:
            issues.extend(row_issues)
            continue
        loadable_rows.append({field_name: transformed_row.get(field_name, "") for field_name in field_order})

    rejected_row_numbers = {issue.row_number for issue in issues}
    result = DryRunResult(
        run_id=run_id,
        spec_id=string_or_default(spec.get("spec_id"), "unknown"),
        spec_version=string_or_default(spec.get("version"), "unknown"),
        spec_path=resolved_spec_path,
        out_dir=resolved_out_dir,
        run_path=resolved_out_dir / "run.json",
        summary_path=resolved_out_dir / "dry-run-summary.json",
        rejects_path=resolved_out_dir / "rejects.csv",
        load_preview_path=resolved_out_dir / "load-preview.csv",
        blue_evidence_path=resolved_out_dir / "blue-team-evidence.json",
        red_review_input_path=resolved_out_dir / "red-team-review-input.json",
        batch=batch,
        source_row_count=batch.row_count,
        loadable_row_count=len(loadable_rows),
        rejected_row_count=len(rejected_row_numbers),
        issue_count=len(issues),
        started_at=started_at,
        finished_at=utc_now(),
        status="completed",
    )

    write_run_artifacts(result, field_order, loadable_rows, issues, batch.headers)
    return result


def write_failure_artifacts(
    project_dir: Path,
    out_dir: Path,
    run_id: str,
    spec_id: str,
    spec_version: str,
    spec_path: Path,
    source_path: Path,
    source_type: str,
    message: str,
    status: str = "failed",
) -> DryRunResult:
    resolved_project_dir = project_dir.resolve()
    resolved_out_dir = resolve_path(resolved_project_dir, out_dir)
    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    resolved_source_path = resolve_path(resolved_project_dir, source_path)
    batch = SourceBatch(
        source_path=resolved_source_path,
        source_type=source_type,
        sheet_name=None,
        headers=[],
        rows=[],
        row_count=0,
        header_hash="",
        batch_id="unknown",
    )
    result = DryRunResult(
        run_id=run_id,
        spec_id=spec_id,
        spec_version=spec_version,
        spec_path=resolve_path(resolved_project_dir, spec_path),
        out_dir=resolved_out_dir,
        run_path=resolved_out_dir / "run.json",
        summary_path=resolved_out_dir / "dry-run-summary.json",
        rejects_path=resolved_out_dir / "rejects.csv",
        load_preview_path=resolved_out_dir / "load-preview.csv",
        blue_evidence_path=resolved_out_dir / "blue-team-evidence.json",
        red_review_input_path=resolved_out_dir / "red-team-review-input.json",
        batch=batch,
        source_row_count=0,
        loadable_row_count=0,
        rejected_row_count=0,
        issue_count=1,
        started_at=utc_now(),
        finished_at=utc_now(),
        status=status,
    )
    write_run_artifacts(
        result,
        [],
        [],
        [
            RowIssue(
                row_number=0,
                field_name="system",
                issue_code="run_failed",
                severity="error",
                source_value="",
                message=message,
                source_row={},
            )
        ],
        [],
    )
    return result


def print_dry_run_summary(result: DryRunResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"spec_version={result.spec_version}")
    print(f"source_row_count={result.source_row_count}")
    print(f"loadable_row_count={result.loadable_row_count}")
    print(f"rejected_row_count={result.rejected_row_count}")
    print(f"issue_count={result.issue_count}")
    print(f"out_dir={result.out_dir}")


def load_source_batch(source_path: Path, sheet_name: str | None) -> SourceBatch:
    suffix = source_path.suffix.lower()
    if suffix == ".csv":
        return load_csv_batch(source_path)
    if suffix == ".xlsx":
        return load_xlsx_batch(source_path, sheet_name)
    raise SourceReadError(f"unsupported source type for '{source_path.name}'")


def load_csv_batch(source_path: Path) -> SourceBatch:
    if not source_path.exists():
        raise SourceReadError(f"source file not found: {source_path}")

    with source_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            headers = next(reader)
        except StopIteration as exc:
            raise SourceReadError("source csv is empty") from exc

        if not headers:
            raise SourceReadError("source csv header is empty")

        ensure_valid_headers(headers, "source csv")
        duplicates = find_duplicates(headers)
        if duplicates:
            raise SourceReadError(f"source csv has duplicate headers: {', '.join(duplicates)}")

        rows: list[tuple[int, dict[str, str]]] = []
        for row_number, values in enumerate(reader, start=2):
            if len(values) != len(headers):
                raise SourceReadError(
                    f"row {row_number} has {len(values)} values but expected {len(headers)}"
                )
            rows.append((row_number, dict(zip(headers, values, strict=True))))

    header_hash = hashlib.sha256("|".join(headers).encode("utf-8")).hexdigest()
    batch_key = f"{source_path.resolve()}|csv|{len(rows)}|{header_hash}"
    batch_id = hashlib.sha256(batch_key.encode("utf-8")).hexdigest()[:16]
    return SourceBatch(
        source_path=source_path.resolve(),
        source_type="csv",
        sheet_name=None,
        headers=headers,
        rows=rows,
        row_count=len(rows),
        header_hash=header_hash,
        batch_id=batch_id,
    )


def load_xlsx_batch(source_path: Path, sheet_name: str | None) -> SourceBatch:
    if not source_path.exists():
        raise SourceReadError(f"source file not found: {source_path}")

    try:
        with zipfile.ZipFile(source_path) as workbook:
            workbook_root = read_xml_root(workbook, "xl/workbook.xml")
            relationship_root = read_xml_root(workbook, "xl/_rels/workbook.xml.rels")
            shared_strings = load_shared_strings(workbook)
            sheet = resolve_sheet(workbook_root, relationship_root, sheet_name)
            headers, rows = load_sheet_rows(workbook, sheet["target"], shared_strings)
    except zipfile.BadZipFile as exc:
        raise SourceReadError(f"source xlsx is invalid: {source_path}") from exc

    header_hash = hashlib.sha256("|".join(headers).encode("utf-8")).hexdigest()
    batch_key = f"{source_path.resolve()}|xlsx|{sheet['name']}|{len(rows)}|{header_hash}"
    batch_id = hashlib.sha256(batch_key.encode("utf-8")).hexdigest()[:16]
    return SourceBatch(
        source_path=source_path.resolve(),
        source_type="xlsx",
        sheet_name=sheet["name"],
        headers=headers,
        rows=rows,
        row_count=len(rows),
        header_hash=header_hash,
        batch_id=batch_id,
    )


def read_xml_root(workbook: zipfile.ZipFile, member_name: str) -> ElementTree.Element:
    try:
        with workbook.open(member_name) as handle:
            return ElementTree.parse(handle).getroot()
    except KeyError as exc:
        raise SourceReadError(f"xlsx is missing required part: {member_name}") from exc
    except ElementTree.ParseError as exc:
        raise SourceReadError(f"xlsx xml is invalid: {member_name}") from exc


def load_shared_strings(workbook: zipfile.ZipFile) -> list[str]:
    try:
        root = read_xml_root(workbook, "xl/sharedStrings.xml")
    except SourceReadError:
        return []

    values: list[str] = []
    for item in root.findall("main:si", XML_NS):
        fragments = [node.text or "" for node in item.findall(".//main:t", XML_NS)]
        values.append("".join(fragments))
    return values


def resolve_sheet(
    workbook_root: ElementTree.Element,
    relationship_root: ElementTree.Element,
    sheet_name: str | None,
) -> dict[str, str]:
    relationship_map: dict[str, str] = {}
    for relationship in relationship_root.findall("pkgrel:Relationship", XML_NS):
        rel_id = relationship.attrib.get("Id", "").strip()
        target = relationship.attrib.get("Target", "").strip()
        if rel_id and target:
            relationship_map[rel_id] = target

    sheets: list[dict[str, str]] = []
    for sheet in workbook_root.findall("main:sheets/main:sheet", XML_NS):
        name = sheet.attrib.get("name", "").strip()
        relationship_id = sheet.attrib.get(f"{{{XML_NS['rel']}}}id", "").strip()
        target = relationship_map.get(relationship_id, "").strip()
        if not name or not target:
            continue
        normalized_target = target.lstrip("/")
        normalized_target = normalize_xlsx_member_name(normalized_target)
        sheets.append({"name": name, "target": normalized_target})

    if not sheets:
        raise SourceReadError("xlsx workbook has no readable worksheets")

    if sheet_name:
        for sheet in sheets:
            if sheet["name"] == sheet_name:
                return sheet
        available = ", ".join(sheet["name"] for sheet in sheets)
        raise SourceReadError(f"worksheet '{sheet_name}' was not found; available sheets: {available}")

    if len(sheets) > 1:
        available = ", ".join(sheet["name"] for sheet in sheets)
        raise SourceReadError(f"xlsx has multiple sheets; provide --sheet. available sheets: {available}")
    return sheets[0]


def load_sheet_rows(
    workbook: zipfile.ZipFile,
    worksheet_target: str,
    shared_strings: list[str],
) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    worksheet_root = read_xml_root(workbook, worksheet_target)
    sheet_data = worksheet_root.find("main:sheetData", XML_NS)
    if sheet_data is None:
        raise SourceReadError("xlsx worksheet is missing sheetData")

    row_elements = sheet_data.findall("main:row", XML_NS)
    if not row_elements:
        raise SourceReadError("xlsx worksheet is empty")

    header_values = extract_row_values(row_elements[0], shared_strings)
    if not header_values:
        raise SourceReadError("xlsx worksheet header is empty")

    ensure_valid_headers(header_values, "xlsx worksheet")
    duplicates = find_duplicates(header_values)
    if duplicates:
        raise SourceReadError(f"xlsx worksheet has duplicate headers: {', '.join(duplicates)}")

    rows: list[tuple[int, dict[str, str]]] = []
    for fallback_row_number, row_element in enumerate(row_elements[1:], start=2):
        values = extract_row_values(row_element, shared_strings)
        if len(values) < len(header_values):
            values.extend([""] * (len(header_values) - len(values)))
        elif len(values) > len(header_values):
            values = values[: len(header_values)]

        row_number = parse_excel_row_number(row_element.attrib.get("r"), fallback_row_number)
        rows.append((row_number, dict(zip(header_values, values, strict=True))))
    return header_values, rows


def extract_row_values(row_element: ElementTree.Element, shared_strings: list[str]) -> list[str]:
    cells_by_index: dict[int, str] = {}
    for cell in row_element.findall("main:c", XML_NS):
        reference = cell.attrib.get("r", "")
        column_index = column_reference_to_index(reference)
        cells_by_index[column_index] = read_cell_value(cell, shared_strings)

    if not cells_by_index:
        return []

    max_index = max(cells_by_index)
    return [cells_by_index.get(index, "") for index in range(max_index + 1)]


def select_sheet_name(spec: dict[str, object], cli_sheet_name: str | None) -> str | None:
    if isinstance(cli_sheet_name, str) and cli_sheet_name.strip():
        return cli_sheet_name.strip()
    source = spec.get("source")
    if not isinstance(source, dict):
        return None
    source_sheet_name = source.get("sheet")
    if isinstance(source_sheet_name, str) and source_sheet_name.strip():
        return source_sheet_name.strip()
    return None


def read_cell_value(cell: ElementTree.Element, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        return "".join(node.text or "" for node in cell.findall(".//main:t", XML_NS))

    value_node = cell.find("main:v", XML_NS)
    raw_value = value_node.text if value_node is not None and value_node.text is not None else ""

    if cell_type == "s":
        if not raw_value.strip():
            return ""
        try:
            return shared_strings[int(raw_value)]
        except (ValueError, IndexError) as exc:
            raise SourceReadError(f"xlsx shared string index is invalid: {raw_value}") from exc
    if cell_type == "b":
        return "true" if raw_value == "1" else "false"
    return raw_value


def column_reference_to_index(reference: str) -> int:
    letters = "".join(character for character in reference if character.isalpha()).upper()
    if not letters:
        return 0
    index = 0
    for character in letters:
        index = index * 26 + (ord(character) - ord("A") + 1)
    return index - 1


def parse_excel_row_number(reference: str | None, fallback: int) -> int:
    if isinstance(reference, str):
        digits = "".join(character for character in reference if character.isdigit())
        if digits:
            return int(digits)
    return fallback


def ensure_valid_headers(headers: list[str], source_label: str) -> None:
    empty_positions = [str(index) for index, value in enumerate(headers, start=1) if not value.strip()]
    if empty_positions:
        raise SourceReadError(
            f"{source_label} has empty header columns at positions: {', '.join(empty_positions)}"
        )


def normalize_xlsx_member_name(target: str) -> str:
    segments = target.replace("\\", "/").split("/")
    normalized_segments: list[str] = ["xl"]
    if segments and segments[0] == "xl":
        segments = segments[1:]

    for segment in segments:
        if not segment or segment == ".":
            continue
        if segment == "..":
            if len(normalized_segments) > 1:
                normalized_segments.pop()
            continue
        normalized_segments.append(segment)

    normalized_target = "/".join(normalized_segments)
    if not normalized_target.startswith("xl/"):
        raise SourceReadError(f"xlsx worksheet target is invalid: {target}")
    return normalized_target


def parse_schema(schema: dict[str, object]) -> tuple[list[str], dict[str, dict[str, object]]]:
    fields = schema.get("fields")
    if not isinstance(fields, list):
        raise DryRunCommandError("schema.fields must be a list")

    field_order: list[str] = []
    field_map: dict[str, dict[str, object]] = {}
    for field in fields:
        if not isinstance(field, dict):
            raise DryRunCommandError("schema.fields entries must be mappings")
        name = field.get("name")
        if not isinstance(name, str) or not name.strip():
            raise DryRunCommandError("schema field name must be a non-empty string")
        field_type = field.get("type")
        if not isinstance(field_type, str) or field_type not in SUPPORTED_FIELD_TYPES:
            raise DryRunCommandError(f"schema field '{name}' has unsupported type '{field_type}'")
        field_order.append(name)
        field_map[name] = field
    return field_order, field_map


def parse_mappings(spec: dict[str, object]) -> list[dict[str, object]]:
    mappings = spec.get("mappings")
    if not isinstance(mappings, list):
        raise DryRunCommandError("spec.mappings must be a list")
    normalized: list[dict[str, object]] = []
    for mapping in mappings:
        if not isinstance(mapping, dict):
            raise DryRunCommandError("spec.mappings entries must be mappings")
        normalized.append(mapping)
    return normalized


def parse_rules(spec: dict[str, object]) -> list[dict[str, object]]:
    rules = spec.get("rules")
    if not isinstance(rules, list):
        raise DryRunCommandError("spec.rules must be a list")
    normalized: list[dict[str, object]] = []
    for rule in rules:
        if not isinstance(rule, dict):
            raise DryRunCommandError("spec.rules entries must be mappings")
        normalized.append(rule)
    return normalized


def ensure_source_columns_exist(headers: list[str], mappings: list[dict[str, object]]) -> None:
    missing: list[str] = []
    for mapping in mappings:
        transform = mapping.get("transform")
        if transform not in {"copy", "code_map"}:
            continue
        source_column = mapping.get("source_column")
        if isinstance(source_column, str) and source_column not in headers:
            missing.append(source_column)
    if missing:
        raise DryRunCommandError(
            f"source is missing required columns: {', '.join(sorted(set(missing)))}"
        )


def classify_row(
    source_row: dict[str, str],
    row_number: int,
    schema_fields: dict[str, dict[str, object]],
    mappings: list[dict[str, object]],
    rules: list[dict[str, object]],
) -> tuple[dict[str, object], list[RowIssue]]:
    transformed: dict[str, object] = {}
    issues: list[RowIssue] = []

    for mapping in mappings:
        field_name = string_or_default(mapping.get("target_field"), "unknown")
        value, mapping_issue = apply_mapping(mapping, source_row, row_number)
        if mapping_issue is not None:
            issues.append(mapping_issue)
            continue

        coerced_value, type_issue = coerce_value(schema_fields[field_name], value, row_number, source_row)
        transformed[field_name] = coerced_value
        if type_issue is not None:
            issues.append(type_issue)

    for field_name, field_meta in schema_fields.items():
        if field_meta.get("required") is True and is_empty_value(transformed.get(field_name)):
            issues.append(
                RowIssue(
                    row_number=row_number,
                    field_name=field_name,
                    issue_code="required_missing",
                    severity="error",
                    source_value="",
                    message=f"required field '{field_name}' is empty",
                    source_row=source_row,
                )
            )

    required_issue_fields = {
        issue.field_name
        for issue in issues
        if issue.issue_code == "required_missing"
    }
    for rule in rules:
        field_name = string_or_default(rule.get("field"), "unknown")
        rule_type = string_or_default(rule.get("type"), "unknown")
        value = transformed.get(field_name)

        if rule_type == "required" and is_empty_value(value) and field_name not in required_issue_fields:
            issues.append(
                RowIssue(
                    row_number=row_number,
                    field_name=field_name,
                    issue_code="required_missing",
                    severity="error",
                    source_value=value_to_string(value),
                    message=f"rule required failed for field '{field_name}'",
                    source_row=source_row,
                )
            )
        elif rule_type == "allowed_values":
            params = rule.get("params")
            allowed_values = []
            if isinstance(params, dict):
                values = params.get("values")
                if isinstance(values, list):
                    allowed_values = [value_to_string(item) for item in values]
            if value_to_string(value) not in allowed_values:
                issues.append(
                    RowIssue(
                        row_number=row_number,
                        field_name=field_name,
                        issue_code="rule_violation",
                        severity="error",
                        source_value=value_to_string(value),
                        message=f"field '{field_name}' is not in allowed_values",
                        source_row=source_row,
                    )
                )

    return transformed, dedupe_issues(issues)


def apply_mapping(
    mapping: dict[str, object],
    source_row: dict[str, str],
    row_number: int,
) -> tuple[object, RowIssue | None]:
    transform = mapping.get("transform")
    field_name = string_or_default(mapping.get("target_field"), "unknown")
    source_column = string_or_default(mapping.get("source_column"), "")
    default_value = mapping.get("default")

    if transform == "copy":
        value = source_row.get(source_column, "")
        if is_empty_value(value) and default_value is not None:
            return default_value, None
        return value, None

    if transform == "literal":
        params = mapping.get("params")
        if isinstance(params, dict) and "value" in params:
            return params["value"], None
        if default_value is not None:
            return default_value, None
        return "", None

    if transform == "code_map":
        raw_value = source_row.get(source_column, "")
        if is_empty_value(raw_value) and default_value is not None:
            return default_value, None
        params = mapping.get("params")
        code_map = params.get("mapping") if isinstance(params, dict) else None
        if not isinstance(code_map, dict):
            return "", RowIssue(
                row_number=row_number,
                field_name=field_name,
                issue_code="unsupported_transform_params",
                severity="error",
                source_value=value_to_string(raw_value),
                message=f"code_map for '{field_name}' requires params.mapping",
                source_row=source_row,
            )
        if raw_value not in code_map:
            return "", RowIssue(
                row_number=row_number,
                field_name=field_name,
                issue_code="unknown_code",
                severity="error",
                source_value=value_to_string(raw_value),
                message=f"source code '{raw_value}' is not mapped for field '{field_name}'",
                source_row=source_row,
            )
        return code_map[raw_value], None

    return "", RowIssue(
        row_number=row_number,
        field_name=field_name,
        issue_code="unsupported_transform",
        severity="error",
        source_value="",
        message=f"transform '{transform}' is unsupported",
        source_row=source_row,
    )


def coerce_value(
    field_meta: dict[str, object],
    value: object,
    row_number: int,
    source_row: dict[str, str],
) -> tuple[object, RowIssue | None]:
    field_name = string_or_default(field_meta.get("name"), "unknown")
    field_type = string_or_default(field_meta.get("type"), "text")
    if is_empty_value(value):
        return "", None

    if field_type == "text":
        return value_to_string(value), None

    if field_type == "integer":
        raw = value_to_string(value)
        try:
            return int(raw), None
        except ValueError:
            return "", RowIssue(
                row_number=row_number,
                field_name=field_name,
                issue_code="type_mismatch",
                severity="error",
                source_value=raw,
                message=f"field '{field_name}' expects integer",
                source_row=source_row,
            )

    if field_type == "numeric":
        raw = value_to_string(value)
        try:
            return Decimal(raw), None
        except (InvalidOperation, ValueError):
            return "", RowIssue(
                row_number=row_number,
                field_name=field_name,
                issue_code="type_mismatch",
                severity="error",
                source_value=raw,
                message=f"field '{field_name}' expects numeric",
                source_row=source_row,
            )

    if field_type == "boolean":
        raw = value_to_string(value).strip().lower()
        if raw in {"true", "1", "y", "yes"}:
            return True, None
        if raw in {"false", "0", "n", "no"}:
            return False, None
        return "", RowIssue(
            row_number=row_number,
            field_name=field_name,
            issue_code="type_mismatch",
            severity="error",
            source_value=value_to_string(value),
            message=f"field '{field_name}' expects boolean",
            source_row=source_row,
        )

    return "", RowIssue(
        row_number=row_number,
        field_name=field_name,
        issue_code="unsupported_type",
        severity="error",
        source_value=value_to_string(value),
        message=f"field '{field_name}' has unsupported type '{field_type}'",
        source_row=source_row,
    )


def write_run_artifacts(
    result: DryRunResult,
    field_order: list[str],
    loadable_rows: list[dict[str, object]],
    issues: list[RowIssue],
    source_headers: list[str],
) -> None:
    result.run_path.write_text(
        json.dumps(
            {
                "run_id": result.run_id,
                "mode": "dry-run",
                "status": result.status,
                "spec_id": result.spec_id,
                "spec_version": result.spec_version,
                "spec_path": str(result.spec_path),
                "batch_id": result.batch.batch_id,
                "source_type": result.batch.source_type,
                "source_path": str(result.batch.source_path),
                "sheet_name": result.batch.sheet_name,
                "started_at": result.started_at,
                "finished_at": result.finished_at,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    result.summary_path.write_text(
        json.dumps(result.to_summary(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    issue_summary = summarize_issues(issues)
    blue_evidence = {
        "run_id": result.run_id,
        "role": "blue-team",
        "spec_id": result.spec_id,
        "spec_version": result.spec_version,
        "spec_path": str(result.spec_path),
        "source_path": str(result.batch.source_path),
        "source_row_count": result.source_row_count,
        "loadable_row_count": result.loadable_row_count,
        "rejected_row_count": result.rejected_row_count,
        "issue_count": result.issue_count,
        "pii_safe_default": PII_SAFE_DEFAULT,
        "issue_summary": issue_summary,
        "load_preview_path": str(result.load_preview_path),
        "rejects_path": str(result.rejects_path),
        "generated_at": result.finished_at,
    }
    result.blue_evidence_path.write_text(
        json.dumps(blue_evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    red_review_input = {
        "run_id": result.run_id,
        "role": "red-team-input",
        "spec_id": result.spec_id,
        "spec_version": result.spec_version,
        "spec_path": str(result.spec_path),
        "source_row_count": result.source_row_count,
        "loadable_row_count": result.loadable_row_count,
        "rejected_row_count": result.rejected_row_count,
        "issue_count": result.issue_count,
        "pii_safe_default": PII_SAFE_DEFAULT,
        "issue_summary": issue_summary,
        "artifact_paths": {
            "blue_evidence": str(result.blue_evidence_path),
            "load_preview": str(result.load_preview_path),
            "rejects": str(result.rejects_path),
        },
        "generated_at": result.finished_at,
    }
    result.red_review_input_path.write_text(
        json.dumps(red_review_input, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    with result.load_preview_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=field_order)
        writer.writeheader()
        for row in loadable_rows:
            writer.writerow({key: value_to_string(value) for key, value in row.items()})

    reject_headers = [
        "row_number",
        "field_name",
        "issue_code",
        "severity",
        "source_value",
        "message",
        *source_headers,
    ]
    with result.rejects_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=reject_headers)
        writer.writeheader()
        for issue in issues:
            writer.writerow(
                {
                    "row_number": issue.row_number,
                    "field_name": issue.field_name,
                    "issue_code": issue.issue_code,
                    "severity": issue.severity,
                    "source_value": redact_text(issue.source_value),
                    "message": issue.message,
                    **redact_row({header: issue.source_row.get(header, "") for header in source_headers}),
                }
            )


def dedupe_issues(issues: list[RowIssue]) -> list[RowIssue]:
    seen: set[tuple[int, str, str, str]] = set()
    deduped: list[RowIssue] = []
    for issue in issues:
        key = (issue.row_number, issue.field_name, issue.issue_code, issue.message)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(issue)
    return deduped


def summarize_issues(issues: list[RowIssue]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue.issue_code] = counts.get(issue.issue_code, 0) + 1
    return dict(sorted(counts.items()))


def is_empty_value(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False


def value_to_string(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def string_or_default(value: object, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value
    return default


def find_duplicates(values: list[str]) -> list[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
