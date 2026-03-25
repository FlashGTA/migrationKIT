from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


SUPPORTED_SOURCE_TYPES = {"csv", "xlsx"}
SUPPORTED_DATABASES = {"postgresql"}
SUPPORTED_TRANSFORMS = {"copy", "literal", "code_map"}
SUPPORTED_FIELD_TYPES = {"text", "integer", "numeric", "boolean"}
SUPPORTED_RULE_TYPES = {"required", "allowed_values"}
SCHEMA_TOP_LEVEL_KEYS = {"schema_id", "target", "fields", "constraints"}
SCHEMA_TARGET_KEYS = {"database", "schema", "table"}
SCHEMA_FIELD_KEYS = {"name", "type", "required", "source_hint"}
SPEC_TOP_LEVEL_KEYS = {
    "spec_id",
    "version",
    "status",
    "target_table",
    "schema_ref",
    "source",
    "approval",
    "mappings",
    "rules",
}
SPEC_SOURCE_KEYS = {"path", "type", "sheet"}
SPEC_APPROVAL_KEYS = {
    "required",
    "status",
    "approver_id",
    "decision",
    "decision_note",
    "approved_at",
}
SPEC_MAPPING_KEYS = {"target_field", "source_column", "transform", "params", "default"}
SPEC_RULE_KEYS = {"field", "type", "params", "severity"}


class ValidationCommandError(Exception):
    """Raised when the validate-spec command cannot complete normally."""


@dataclass(slots=True)
class ValidationResult:
    run_id: str
    generated_at: str
    spec_path: Path
    schema_path: Path | None
    report_path: Path
    spec_id: str
    spec_version: str
    is_valid: bool
    errors: list[str]
    warnings: list[str]

    def to_report(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "generated_at": self.generated_at,
            "spec_path": str(self.spec_path),
            "schema_path": str(self.schema_path) if self.schema_path else None,
            "report_path": str(self.report_path),
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "is_valid": self.is_valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": self.errors,
            "warnings": self.warnings,
        }


def validate_spec_file(project_dir: Path, spec_path: Path, run_id: str) -> ValidationResult:
    resolved_project_dir = project_dir.resolve()
    resolved_spec_path = resolve_path(resolved_project_dir, spec_path)
    if not resolved_spec_path.exists():
        raise ValidationCommandError(f"spec file not found: {resolved_spec_path}")

    spec_data = load_yaml_document(resolved_spec_path)
    if not isinstance(spec_data, dict):
        raise ValidationCommandError("spec root must be a mapping")

    schema_ref = spec_data.get("schema_ref")
    if not isinstance(schema_ref, str) or not schema_ref.strip():
        raise ValidationCommandError("spec.schema_ref must be a non-empty string")

    resolved_schema_path = resolve_reference_path(
        resolved_project_dir,
        resolved_spec_path.parent,
        Path(schema_ref),
    )
    if not resolved_schema_path.exists():
        raise ValidationCommandError(f"schema file not found: {resolved_schema_path}")

    schema_data = load_yaml_document(resolved_schema_path)
    if not isinstance(schema_data, dict):
        raise ValidationCommandError("schema root must be a mapping")

    errors: list[str] = []
    warnings: list[str] = []

    validate_schema_shape(schema_data, errors)
    validate_spec_shape(spec_data, errors)
    cross_validate(spec_data, schema_data, errors, warnings)

    report_path = resolved_project_dir / "reports" / "validation-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    generated_at = utc_now()
    result = ValidationResult(
        run_id=run_id,
        generated_at=generated_at,
        spec_path=resolved_spec_path,
        schema_path=resolved_schema_path,
        report_path=report_path,
        spec_id=string_or_default(spec_data.get("spec_id"), "unknown"),
        spec_version=string_or_default(spec_data.get("version"), "unknown"),
        is_valid=not errors,
        errors=errors,
        warnings=warnings,
    )
    report_path.write_text(
        json.dumps(result.to_report(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result


def build_failure_result(
    project_dir: Path,
    spec_path: Path,
    run_id: str,
    message: str,
) -> ValidationResult:
    resolved_project_dir = project_dir.resolve()
    report_path = resolved_project_dir / "reports" / "validation-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_spec_path = resolve_path(resolved_project_dir, spec_path)
    result = ValidationResult(
        run_id=run_id,
        generated_at=utc_now(),
        spec_path=resolved_spec_path,
        schema_path=None,
        report_path=report_path,
        spec_id="unknown",
        spec_version="unknown",
        is_valid=False,
        errors=[message],
        warnings=[],
    )
    report_path.write_text(
        json.dumps(result.to_report(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result


def validate_schema_shape(schema: dict[str, object], errors: list[str]) -> None:
    require_keys(schema, {"schema_id", "target", "fields"}, "schema", errors)
    reject_unknown_keys(schema, SCHEMA_TOP_LEVEL_KEYS, "schema", errors)

    target = schema.get("target")
    if not isinstance(target, dict):
        errors.append("schema.target must be a mapping")
    else:
        require_keys(target, SCHEMA_TARGET_KEYS, "schema.target", errors)
        reject_unknown_keys(target, SCHEMA_TARGET_KEYS, "schema.target", errors)
        database = target.get("database")
        if isinstance(database, str) and database not in SUPPORTED_DATABASES:
            errors.append(
                f"schema.target.database '{database}' is unsupported; expected one of {sorted(SUPPORTED_DATABASES)}"
            )

    fields = schema.get("fields")
    if not isinstance(fields, list) or not fields:
        errors.append("schema.fields must be a non-empty list")
        return

    seen_names: set[str] = set()
    for index, field in enumerate(fields, start=1):
        location = f"schema.fields[{index}]"
        if not isinstance(field, dict):
            errors.append(f"{location} must be a mapping")
            continue
        require_keys(field, {"name", "type", "required"}, location, errors)
        reject_unknown_keys(field, SCHEMA_FIELD_KEYS, location, errors)
        name = field.get("name")
        field_type = field.get("type")
        if isinstance(field_type, str) and field_type not in SUPPORTED_FIELD_TYPES:
            errors.append(
                f"{location}.type '{field_type}' is unsupported; expected one of {sorted(SUPPORTED_FIELD_TYPES)}"
            )
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{location}.name must be a non-empty string")
            continue
        if name in seen_names:
            errors.append(f"schema field '{name}' is duplicated")
        seen_names.add(name)


def validate_spec_shape(spec: dict[str, object], errors: list[str]) -> None:
    require_keys(
        spec,
        {"spec_id", "version", "status", "target_table", "schema_ref", "source", "approval", "mappings", "rules"},
        "spec",
        errors,
    )
    reject_unknown_keys(spec, SPEC_TOP_LEVEL_KEYS, "spec", errors)

    source = spec.get("source")
    if not isinstance(source, dict):
        errors.append("spec.source must be a mapping")
    else:
        require_keys(source, {"path", "type"}, "spec.source", errors)
        reject_unknown_keys(source, SPEC_SOURCE_KEYS, "spec.source", errors)
        source_type = source.get("type")
        if isinstance(source_type, str) and source_type not in SUPPORTED_SOURCE_TYPES:
            errors.append(
                f"spec.source.type '{source_type}' is unsupported; expected one of {sorted(SUPPORTED_SOURCE_TYPES)}"
            )

    approval = spec.get("approval")
    if not isinstance(approval, dict):
        errors.append("spec.approval must be a mapping")
    else:
        require_keys(approval, {"required", "status"}, "spec.approval", errors)
        reject_unknown_keys(approval, SPEC_APPROVAL_KEYS, "spec.approval", errors)

    mappings = spec.get("mappings")
    if not isinstance(mappings, list) or not mappings:
        errors.append("spec.mappings must be a non-empty list")
    else:
        for index, mapping in enumerate(mappings, start=1):
            location = f"spec.mappings[{index}]"
            if not isinstance(mapping, dict):
                errors.append(f"{location} must be a mapping")
                continue
            require_keys(mapping, {"target_field", "source_column", "transform"}, location, errors)
            reject_unknown_keys(mapping, SPEC_MAPPING_KEYS, location, errors)
            transform = mapping.get("transform")
            if isinstance(transform, str) and transform not in SUPPORTED_TRANSFORMS:
                errors.append(
                    f"{location}.transform '{transform}' is unsupported; expected one of {sorted(SUPPORTED_TRANSFORMS)}"
                )

    rules = spec.get("rules")
    if not isinstance(rules, list):
        errors.append("spec.rules must be a list")
    else:
        for index, rule in enumerate(rules, start=1):
            location = f"spec.rules[{index}]"
            if not isinstance(rule, dict):
                errors.append(f"{location} must be a mapping")
                continue
            require_keys(rule, {"field", "type"}, location, errors)
            reject_unknown_keys(rule, SPEC_RULE_KEYS, location, errors)
            rule_type = rule.get("type")
            if isinstance(rule_type, str) and rule_type not in SUPPORTED_RULE_TYPES:
                errors.append(
                    f"{location}.type '{rule_type}' is unsupported; expected one of {sorted(SUPPORTED_RULE_TYPES)}"
                )


def cross_validate(
    spec: dict[str, object],
    schema: dict[str, object],
    errors: list[str],
    warnings: list[str],
) -> None:
    target = schema.get("target", {})
    if isinstance(target, dict):
        schema_table = ".".join(
            [
                string_or_default(target.get("schema"), ""),
                string_or_default(target.get("table"), ""),
            ]
        ).strip(".")
        target_table = spec.get("target_table")
        if schema_table and isinstance(target_table, str) and target_table != schema_table:
            errors.append(
                f"spec.target_table '{target_table}' does not match schema target '{schema_table}'"
            )

    schema_fields = schema.get("fields", [])
    field_names = {
        field["name"]
        for field in schema_fields
        if isinstance(field, dict) and isinstance(field.get("name"), str)
    }

    mappings = spec.get("mappings", [])
    mapped_fields: list[str] = []
    if isinstance(mappings, list):
        for index, mapping in enumerate(mappings, start=1):
            if not isinstance(mapping, dict):
                continue
            target_field = mapping.get("target_field")
            if isinstance(target_field, str):
                mapped_fields.append(target_field)
                if target_field not in field_names:
                    errors.append(
                        f"spec.mappings[{index}].target_field '{target_field}' does not exist in schema.fields"
                    )

    duplicate_targets = duplicated_values(mapped_fields)
    for target_field in duplicate_targets:
        errors.append(f"target field '{target_field}' is mapped more than once")

    rules = spec.get("rules", [])
    if isinstance(rules, list):
        for index, rule in enumerate(rules, start=1):
            if not isinstance(rule, dict):
                continue
            field_name = rule.get("field")
            if isinstance(field_name, str) and field_name not in field_names:
                errors.append(f"spec.rules[{index}].field '{field_name}' does not exist in schema.fields")

    required_fields = {
        field["name"]
        for field in schema_fields
        if isinstance(field, dict) and field.get("required") is True and isinstance(field.get("name"), str)
    }
    missing_required = sorted(required_fields.difference(mapped_fields))
    for field_name in missing_required:
        errors.append(f"required schema field '{field_name}' is missing from spec.mappings")

    if not missing_required and not errors:
        warnings.extend([])


def require_keys(
    payload: dict[str, object],
    required_keys: set[str],
    location: str,
    errors: list[str],
) -> None:
    for key in sorted(required_keys.difference(payload.keys())):
        errors.append(f"{location}.{key} is required")


def reject_unknown_keys(
    payload: dict[str, object],
    allowed_keys: set[str],
    location: str,
    errors: list[str],
) -> None:
    for key in sorted(set(payload.keys()).difference(allowed_keys)):
        errors.append(f"{location}.{key} is unknown")


def duplicated_values(values: list[str]) -> list[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)


def load_yaml_document(path: Path) -> object:
    try:
        import yaml  # type: ignore
    except ModuleNotFoundError:
        return load_yaml_with_ruby(path)

    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def dump_yaml_document(path: Path, payload: object) -> None:
    try:
        import yaml  # type: ignore
    except ModuleNotFoundError:
        dump_yaml_with_ruby(path, payload)
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)


def load_yaml_with_ruby(path: Path) -> object:
    ruby_program = """
require "json"
require "yaml"

payload = YAML.safe_load(
  File.read(ARGV[0], encoding: "UTF-8"),
  permitted_classes: [],
  permitted_symbols: [],
  aliases: false
)

STDOUT.write(JSON.generate(payload))
"""
    completed = subprocess.run(
        ["ruby", "-e", ruby_program, str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.strip() or "unknown ruby yaml error"
        raise ValidationCommandError(f"failed to parse YAML '{path}': {stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValidationCommandError(f"failed to decode YAML JSON bridge for '{path}': {exc}") from exc


def dump_yaml_with_ruby(path: Path, payload: object) -> None:
    ruby_program = """
require "json"
require "yaml"

payload = JSON.parse(STDIN.read)
File.write(ARGV[0], YAML.dump(payload), encoding: "UTF-8")
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        ["ruby", "-e", ruby_program, str(path)],
        check=False,
        capture_output=True,
        text=True,
        input=json.dumps(payload, ensure_ascii=False),
    )
    if completed.returncode != 0:
        stderr = completed.stderr.strip() or "unknown ruby yaml write error"
        raise ValidationCommandError(f"failed to write YAML '{path}': {stderr}")


def resolve_path(base_dir: Path, path: Path) -> Path:
    if path.is_absolute():
        return path.resolve()
    return (base_dir / path).resolve()


def resolve_reference_path(project_dir: Path, spec_dir: Path, path: Path) -> Path:
    if path.is_absolute():
        return path.resolve()

    project_relative = (project_dir / path).resolve()
    if project_relative.exists():
        return project_relative

    return (spec_dir / path).resolve()


def string_or_default(value: object, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value
    return default


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def print_validation_summary(result: ValidationResult, stream: object = sys.stdout) -> None:
    print(f"run_id={result.run_id}", file=stream)
    print(f"spec_id={result.spec_id}", file=stream)
    print(f"spec_version={result.spec_version}", file=stream)
    print(f"is_valid={'true' if result.is_valid else 'false'}", file=stream)
    print(f"error_count={len(result.errors)}", file=stream)
    print(f"warning_count={len(result.warnings)}", file=stream)
    print(f"report_path={result.report_path}", file=stream)

    for error in result.errors:
        print(f"error={error}", file=stream)
    for warning in result.warnings:
        print(f"warning={warning}", file=stream)
