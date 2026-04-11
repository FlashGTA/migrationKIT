from __future__ import annotations

import csv
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .draft_adapter import (
    DraftAdapterContext,
    DraftAdapterError,
    DraftAdapterResult,
    register_draft_adapter,
    resolve_draft_adapter,
)
from .dry_run import SourceBatch, SourceReadError, load_source_batch
from .privacy import PII_SAFE_DEFAULT, redact_text
from .validator import dump_yaml_document, load_yaml_document, resolve_path, string_or_default, utc_now


SUPPORTED_HINT_KEYS = {"field_hints", "fields"}
SUPPORTED_FIELD_HINT_KEYS = {
    "source_column",
    "source_columns",
    "transform",
    "default",
    "allowed_values",
    "code_map",
}
SUPPORTED_DRAFT_TRANSFORMS = {"copy", "literal", "code_map"}


class DraftSpecCommandError(Exception):
    """Raised when draft-spec bootstrap cannot complete safely."""


@dataclass(slots=True)
class DraftSpecResult:
    run_id: str
    spec_id: str
    spec_version: str
    spec_path: Path
    evidence_path: Path
    source_path: Path
    schema_path: Path
    mapping_count: int
    rule_count: int
    suggestion_count: int
    unmatched_field_count: int
    adapter_id: str
    model_label: str
    model_resolution_source: str
    requested_model: str | None


def generate_draft_spec(
    project_dir: Path,
    source_path: Path,
    sheet_name: str | None,
    schema_path: Path,
    out_path: Path,
    run_id: str,
    code_table_path: Path | None = None,
    hints_path: Path | None = None,
    requested_model: str | None = None,
) -> DraftSpecResult:
    resolved_project_dir = project_dir.resolve()
    resolved_source_path = resolve_path(resolved_project_dir, source_path)
    resolved_schema_path = resolve_path(resolved_project_dir, schema_path)
    resolved_out_path = resolve_path(resolved_project_dir, out_path)
    resolved_out_path.parent.mkdir(parents=True, exist_ok=True)

    schema = load_yaml_document(resolved_schema_path)
    if not isinstance(schema, dict):
        raise DraftSpecCommandError("schema root must be a mapping")

    batch = load_source_batch(resolved_source_path, sheet_name)
    schema_fields = load_schema_fields(schema)
    hints_by_field = load_hints(resolved_project_dir, hints_path) if hints_path else {}
    code_maps_by_field = load_code_maps(resolved_project_dir, code_table_path) if code_table_path else {}

    spec_id = infer_spec_id(schema, resolved_out_path)
    created_at = utc_now()
    adapter_selection, adapter_handler = resolve_draft_adapter(requested_model)
    adapter_result = adapter_handler(
        DraftAdapterContext(
            batch=batch,
            schema_fields=schema_fields,
            hints_by_field=hints_by_field,
            code_maps_by_field=code_maps_by_field,
            spec_id=spec_id,
            created_at=created_at,
            requested_model=adapter_selection.requested_model,
            adapter_model=adapter_selection.adapter_model,
        )
    )

    mappings: list[dict[str, object]] = []
    rules: list[dict[str, object]] = []
    evidence_items: list[dict[str, object]] = []
    for suggestion in adapter_result.suggestions:
        evidence_items.append(suggestion["evidence"])
        mapping = suggestion["mapping"]
        if mapping is not None:
            mappings.append(mapping)
        for rule in suggestion["rules"]:
            rules.append(rule)

    spec_payload = {
        "spec_id": spec_id,
        "version": "v0.1.0",
        "status": "draft",
        "target_table": infer_target_table(schema),
        "schema_ref": render_path_for_project(resolved_project_dir, resolved_schema_path),
        "source": build_source_block(resolved_project_dir, batch),
        "approval": {
            "required": True,
            "status": "pending",
        },
        "mappings": mappings,
        "rules": deduplicate_rules(rules),
    }
    dump_yaml_document(resolved_out_path, spec_payload)

    evidence_path = resolved_out_path.with_suffix(".evidence.json")
    evidence_payload = {
        "run_id": run_id,
        "spec_id": spec_id,
        "spec_version": "v0.1.0",
        "mode": "draft-spec-bootstrap",
        "pii_safe_default": PII_SAFE_DEFAULT,
        "adapter_id": adapter_result.adapter_id,
        "model_label": adapter_result.model_label,
        "model_resolution_source": adapter_result.model_resolution_source,
        "requested_model": requested_model,
        "source_path": str(batch.source_path),
        "schema_path": str(resolved_schema_path),
        "spec_path": str(resolved_out_path),
        "created_at": created_at,
        "suggestion_count": len(evidence_items),
        "unmatched_field_count": adapter_result.unmatched_field_count,
        "suggestions": evidence_items,
    }
    evidence_path.write_text(
        json.dumps(evidence_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return DraftSpecResult(
        run_id=run_id,
        spec_id=spec_id,
        spec_version="v0.1.0",
        spec_path=resolved_out_path,
        evidence_path=evidence_path,
        source_path=batch.source_path,
        schema_path=resolved_schema_path,
        mapping_count=len(mappings),
        rule_count=len(spec_payload["rules"]),
        suggestion_count=len(evidence_items),
        unmatched_field_count=adapter_result.unmatched_field_count,
        adapter_id=adapter_result.adapter_id,
        model_label=adapter_result.model_label,
        model_resolution_source=adapter_result.model_resolution_source,
        requested_model=requested_model,
    )


def print_draft_spec_summary(result: DraftSpecResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"spec_id={result.spec_id}")
    print(f"spec_version={result.spec_version}")
    print(f"mapping_count={result.mapping_count}")
    print(f"rule_count={result.rule_count}")
    print(f"suggestion_count={result.suggestion_count}")
    print(f"unmatched_field_count={result.unmatched_field_count}")
    print(f"adapter_id={result.adapter_id}")
    print(f"model_label={result.model_label}")
    print(f"model_resolution_source={result.model_resolution_source}")
    if result.requested_model:
        print(f"requested_model={result.requested_model}")
    print(f"spec_path={result.spec_path}")
    print(f"evidence_path={result.evidence_path}")


def load_schema_fields(schema: dict[str, object]) -> list[dict[str, object]]:
    fields = schema.get("fields")
    if not isinstance(fields, list) or not fields:
        raise DraftSpecCommandError("schema.fields must be a non-empty list")

    normalized_fields: list[dict[str, object]] = []
    for index, field in enumerate(fields, start=1):
        if not isinstance(field, dict):
            raise DraftSpecCommandError(f"schema.fields[{index}] must be a mapping")
        name = field.get("name")
        if not isinstance(name, str) or not name.strip():
            raise DraftSpecCommandError(f"schema.fields[{index}].name must be a non-empty string")
        normalized_fields.append(field)
    return normalized_fields


def load_hints(project_dir: Path, hints_path: Path) -> dict[str, dict[str, object]]:
    resolved_hints_path = resolve_path(project_dir, hints_path)
    payload = load_yaml_document(resolved_hints_path)
    if not isinstance(payload, dict):
        raise DraftSpecCommandError("hints root must be a mapping")

    unknown_keys = sorted(set(payload.keys()).difference(SUPPORTED_HINT_KEYS))
    if unknown_keys:
        raise DraftSpecCommandError(f"hints has unknown top-level keys: {', '.join(unknown_keys)}")

    field_hints = payload.get("field_hints", payload.get("fields", {}))
    if not isinstance(field_hints, dict):
        raise DraftSpecCommandError("hints.field_hints must be a mapping")

    normalized: dict[str, dict[str, object]] = {}
    for field_name, hint in field_hints.items():
        if not isinstance(field_name, str) or not field_name.strip():
            raise DraftSpecCommandError("hints field names must be non-empty strings")
        if not isinstance(hint, dict):
            raise DraftSpecCommandError(f"hints for field '{field_name}' must be a mapping")
        unknown_hint_keys = sorted(set(hint.keys()).difference(SUPPORTED_FIELD_HINT_KEYS))
        if unknown_hint_keys:
            raise DraftSpecCommandError(
                f"hints for field '{field_name}' has unknown keys: {', '.join(unknown_hint_keys)}"
            )
        transform = hint.get("transform")
        if isinstance(transform, str) and transform not in SUPPORTED_DRAFT_TRANSFORMS:
            raise DraftSpecCommandError(
                f"hints for field '{field_name}' uses unsupported transform '{transform}'"
            )
        normalized[field_name] = hint
    return normalized


def load_code_maps(project_dir: Path, code_table_path: Path) -> dict[str, dict[str, str]]:
    resolved_code_table_path = resolve_path(project_dir, code_table_path)
    suffix = resolved_code_table_path.suffix.lower()
    if suffix == ".csv":
        return load_code_maps_from_csv(resolved_code_table_path)
    if suffix in {".yaml", ".yml"}:
        return load_code_maps_from_yaml(resolved_code_table_path)
    raise DraftSpecCommandError(
        f"unsupported code table type for '{resolved_code_table_path.name}'; expected csv or yaml"
    )


def load_code_maps_from_csv(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise DraftSpecCommandError("code table csv header is missing")

        field_key = choose_header(reader.fieldnames, {"field", "target_field", "field_name"})
        source_key = choose_header(reader.fieldnames, {"source", "source_value", "from"})
        target_key = choose_header(reader.fieldnames, {"target", "target_value", "to"})
        if not field_key or not source_key or not target_key:
            raise DraftSpecCommandError(
                "code table csv must include field/source/target columns"
            )

        code_maps: dict[str, dict[str, str]] = {}
        for row_number, row in enumerate(reader, start=2):
            field_name = string_or_default(row.get(field_key), "")
            source_value = string_or_default(row.get(source_key), "")
            target_value = string_or_default(row.get(target_key), "")
            if not field_name or not source_value:
                raise DraftSpecCommandError(
                    f"code table csv row {row_number} must include field and source values"
                )
            code_maps.setdefault(field_name, {})
            code_maps[field_name][source_value] = target_value
    return code_maps


def load_code_maps_from_yaml(path: Path) -> dict[str, dict[str, str]]:
    payload = load_yaml_document(path)
    if not isinstance(payload, dict):
        raise DraftSpecCommandError("code table yaml root must be a mapping")

    if "fields" in payload:
        payload = payload["fields"]
        if not isinstance(payload, dict):
            raise DraftSpecCommandError("code table yaml fields must be a mapping")

    code_maps: dict[str, dict[str, str]] = {}
    for field_name, field_map in payload.items():
        if not isinstance(field_name, str) or not field_name.strip():
            raise DraftSpecCommandError("code table yaml field names must be non-empty strings")
        if not isinstance(field_map, dict):
            raise DraftSpecCommandError(f"code table yaml field '{field_name}' must be a mapping")
        code_maps[field_name] = {str(key): str(value) for key, value in field_map.items()}
    return code_maps


def build_field_suggestion(
    batch: SourceBatch,
    field: dict[str, object],
    hint: dict[str, object],
    code_map: dict[str, str] | None,
    spec_id: str,
    model_label: str,
    created_at: str,
) -> dict[str, object]:
    field_name = string_or_default(field.get("name"), "unknown")
    field_required = field.get("required") is True
    source_hint = string_or_default(field.get("source_hint"), "")
    hint_code_map = normalize_code_map(hint.get("code_map"))

    explicit_source_columns = parse_hint_source_columns(hint)
    if explicit_source_columns:
        for source_column in explicit_source_columns:
            if source_column not in batch.headers:
                raise DraftSpecCommandError(
                    f"hints for field '{field_name}' references unknown source column '{source_column}'"
                )

    match = choose_best_source_column(batch.headers, field_name, source_hint, explicit_source_columns)
    explicit_transform = hint.get("transform")
    if isinstance(explicit_transform, str) and explicit_transform not in SUPPORTED_DRAFT_TRANSFORMS:
        raise DraftSpecCommandError(f"field '{field_name}' has unsupported transform hint '{explicit_transform}'")
    if explicit_transform in {"copy", "code_map"} and not match["source_column"]:
        raise DraftSpecCommandError(
            f"field '{field_name}' requires a source column for transform '{explicit_transform}'"
        )

    transform = choose_transform(explicit_transform, match["source_column"], code_map, hint_code_map)
    default_value = hint.get("default", "")
    allowed_values = normalize_allowed_values(hint.get("allowed_values"))
    if code_map and not allowed_values:
        allowed_values = unique_list(code_map.values())
    elif hint_code_map and not allowed_values:
        allowed_values = unique_list(hint_code_map.values())

    if transform == "code_map" and not code_map and not hint_code_map:
        raise DraftSpecCommandError(f"field '{field_name}' requires code_map entries but none were provided")

    include_mapping = bool(match["source_column"]) or field_required or explicit_transform == "literal" or "default" in hint
    mapping: dict[str, object] | None = None
    if include_mapping:
        mapping = {
            "target_field": field_name,
            "source_column": match["source_column"] or "",
            "transform": transform,
        }
        if transform == "literal":
            mapping["default"] = default_value
        if transform == "code_map":
            mapping["params"] = {"mapping": code_map or hint_code_map}

    rules: list[dict[str, object]] = []
    if field_required:
        rules.append({"field": field_name, "type": "required"})
    if allowed_values:
        rules.append(
            {
                "field": field_name,
                "type": "allowed_values",
                "params": {"values": allowed_values},
            }
        )

    evidence_transform = transform if include_mapping else "unmapped"
    evidence = {
        "spec_id": spec_id,
        "field_name": field_name,
        "source_columns": [match["source_column"]] if match["source_column"] else [],
        "suggested_transform": evidence_transform,
        "evidence_samples": collect_evidence_samples(batch, match["source_column"]),
        "confidence": match["confidence"] if include_mapping else 0.0,
        "model_label": model_label,
        "created_at": created_at,
        "included_in_spec": include_mapping,
        "required": field_required,
        "match_reason": match["reason"],
    }
    if code_map:
        evidence["code_map_size"] = len(code_map)
    if allowed_values:
        evidence["allowed_values"] = allowed_values

    return {"mapping": mapping, "rules": rules, "evidence": evidence}


def run_heuristic_adapter(context: DraftAdapterContext) -> DraftAdapterResult:
    return build_suggestions_from_hints(
        context=context,
        field_hints=context.hints_by_field,
        adapter_id="heuristic-bootstrap",
        model_label="heuristic-bootstrap",
        model_resolution_source="default" if not context.requested_model else "requested",
    )


def run_openai_responses_adapter(context: DraftAdapterContext) -> DraftAdapterResult:
    model_name, model_resolution_source = resolve_openai_model_name(context, "openai-responses")
    ai_field_hints = request_openai_field_hints(context=context, model_name=model_name)
    merged_hints = merge_field_hints(ai_field_hints, context.hints_by_field)
    return build_suggestions_from_hints(
        context=context,
        field_hints=merged_hints,
        adapter_id="openai-responses",
        model_label=model_name,
        model_resolution_source=model_resolution_source,
    )


def run_openai_chat_completions_adapter(context: DraftAdapterContext) -> DraftAdapterResult:
    model_name, model_resolution_source = resolve_openai_model_name(context, "openai-chat-completions")
    ai_field_hints = request_openai_chat_completions_field_hints(context=context, model_name=model_name)
    merged_hints = merge_field_hints(ai_field_hints, context.hints_by_field)
    return build_suggestions_from_hints(
        context=context,
        field_hints=merged_hints,
        adapter_id="openai-chat-completions",
        model_label=model_name,
        model_resolution_source=model_resolution_source,
    )


def resolve_openai_model_name(
    context: DraftAdapterContext,
    adapter_id: str,
) -> tuple[str, str]:
    model_name = context.adapter_model or os.environ.get("OPENAI_DRAFT_MODEL")
    if not model_name:
        raise DraftSpecCommandError(
            f"{adapter_id} adapter requires --model {adapter_id}:<model-name> or OPENAI_DRAFT_MODEL"
        )
    return model_name, "requested" if context.adapter_model else "env-fallback"


def build_suggestions_from_hints(
    context: DraftAdapterContext,
    field_hints: dict[str, dict[str, object]],
    adapter_id: str,
    model_label: str,
    model_resolution_source: str,
) -> DraftAdapterResult:
    suggestions: list[dict[str, object]] = []
    unmatched_field_count = 0

    for field in context.schema_fields:
        field_name = string_or_default(field.get("name"), "")
        suggestion = build_field_suggestion(
            batch=context.batch,
            field=field,
            hint=field_hints.get(field_name, {}),
            code_map=context.code_maps_by_field.get(field_name),
            spec_id=context.spec_id,
            model_label=model_label,
            created_at=context.created_at,
        )
        if suggestion["mapping"] is None:
            unmatched_field_count += 1
        suggestions.append(suggestion)

    return DraftAdapterResult(
        adapter_id=adapter_id,
        model_label=model_label,
        model_resolution_source=model_resolution_source,
        suggestions=suggestions,
        unmatched_field_count=unmatched_field_count,
    )


def request_openai_field_hints(
    context: DraftAdapterContext,
    model_name: str,
) -> dict[str, dict[str, object]]:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise DraftSpecCommandError("OPENAI_API_KEY is required for openai-responses adapter")

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com").rstrip("/")
    request_payload = {
        "model": model_name,
        "instructions": build_openai_instructions(),
        "input": build_openai_input(context),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "migration_draft_hints",
                "strict": True,
                "schema": openai_hint_schema(),
            }
        },
    }
    request = urllib.request.Request(
        url=f"{base_url}/v1/responses",
        data=json.dumps(request_payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    timeout_seconds = read_openai_timeout_seconds()
    max_attempts = read_openai_max_attempts()
    payload = perform_openai_request_with_retry(
        request=request,
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        send_request=send_openai_responses_request,
        error_prefix="openai-responses",
    )
    raw_json = extract_openai_output_text(payload, adapter_id="openai-responses")
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise DraftSpecCommandError("openai-responses output was not valid JSON") from exc
    return parse_openai_field_hints(parsed, adapter_id="openai-responses")


def request_openai_chat_completions_field_hints(
    context: DraftAdapterContext,
    model_name: str,
) -> dict[str, dict[str, object]]:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise DraftSpecCommandError("OPENAI_API_KEY is required for openai-chat-completions adapter")

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com").rstrip("/")
    request_payload = {
        "model": model_name,
        "messages": [
            {
                "role": "system",
                "content": build_openai_instructions(),
            },
            {
                "role": "user",
                "content": build_openai_input(context),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "migration_draft_hints",
                "strict": True,
                "schema": openai_hint_schema(),
            },
        },
    }
    request = urllib.request.Request(
        url=f"{base_url}/v1/chat/completions",
        data=json.dumps(request_payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    timeout_seconds = read_openai_timeout_seconds()
    max_attempts = read_openai_max_attempts()
    payload = perform_openai_request_with_retry(
        request=request,
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        send_request=send_openai_chat_completions_request,
        error_prefix="openai-chat-completions",
    )
    raw_json = extract_openai_chat_completions_output_text(payload, adapter_id="openai-chat-completions")
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise DraftSpecCommandError("openai-chat-completions output was not valid JSON") from exc
    return parse_openai_field_hints(parsed, adapter_id="openai-chat-completions")


def perform_openai_request_with_retry(
    request: urllib.request.Request,
    timeout_seconds: float,
    max_attempts: int,
    send_request: Callable[[urllib.request.Request, float], object],
    error_prefix: str,
) -> object:
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return send_request(request, timeout_seconds)
        except urllib.error.HTTPError as exc:
            last_error = exc
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code not in {408, 409, 429, 500, 502, 503, 504} or attempt == max_attempts:
                raise DraftSpecCommandError(
                    f"{error_prefix} request failed: {exc.code} {detail}"
                ) from exc
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == max_attempts:
                raise DraftSpecCommandError(f"{error_prefix} request failed: {exc.reason}") from exc
        time.sleep(0.5 * attempt)
    if last_error is not None:
        raise DraftSpecCommandError(f"{error_prefix} request failed: {last_error}")
    raise DraftSpecCommandError(f"{error_prefix} request failed")


def send_openai_responses_request(
    request: urllib.request.Request,
    timeout_seconds: float,
) -> object:
    return send_openai_json_request(request, timeout_seconds)


def send_openai_chat_completions_request(
    request: urllib.request.Request,
    timeout_seconds: float,
) -> object:
    return send_openai_json_request(request, timeout_seconds)


def send_openai_json_request(
    request: urllib.request.Request,
    timeout_seconds: float,
) -> object:
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return payload
    except urllib.error.HTTPError:
        raise
    except urllib.error.URLError:
        raise


def read_openai_timeout_seconds() -> float:
    raw_value = os.environ.get("OPENAI_HTTP_TIMEOUT", "30")
    try:
        timeout_seconds = float(raw_value)
    except ValueError as exc:
        raise DraftSpecCommandError("OPENAI_HTTP_TIMEOUT must be numeric") from exc
    if timeout_seconds <= 0:
        raise DraftSpecCommandError("OPENAI_HTTP_TIMEOUT must be greater than zero")
    return timeout_seconds


def read_openai_max_attempts() -> int:
    raw_value = os.environ.get("OPENAI_HTTP_MAX_ATTEMPTS", "3")
    try:
        max_attempts = int(raw_value)
    except ValueError as exc:
        raise DraftSpecCommandError("OPENAI_HTTP_MAX_ATTEMPTS must be an integer") from exc
    if max_attempts < 1 or max_attempts > 5:
        raise DraftSpecCommandError("OPENAI_HTTP_MAX_ATTEMPTS must be between 1 and 5")
    return max_attempts


def build_openai_instructions() -> str:
    return (
        "You generate migration draft hints. "
        "Return JSON only. "
        "Do not invent source columns that are not listed. "
        "Only use transforms copy, literal, or code_map. "
        "If unsure, omit the field hint instead of guessing. "
        "Use code_map only when the provided code table is sufficient."
    )


def build_openai_input(context: DraftAdapterContext) -> str:
    schema_summary = [
        {
            "name": string_or_default(field.get("name"), ""),
            "type": string_or_default(field.get("type"), ""),
            "required": field.get("required") is True,
            "source_hint": string_or_default(field.get("source_hint"), ""),
        }
        for field in context.schema_fields
    ]
    code_map_summary = {
        field_name: sorted(code_map.items())
        for field_name, code_map in sorted(context.code_maps_by_field.items())
    }
    payload = {
        "spec_id": context.spec_id,
        "source_type": context.batch.source_type,
        "sheet_name": context.batch.sheet_name,
        "source_headers": context.batch.headers,
        "source_row_count": context.batch.row_count,
        "schema_fields": schema_summary,
        "existing_hints": context.hints_by_field,
        "code_maps": code_map_summary,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def openai_hint_schema() -> dict[str, object]:
    entry_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["field_name", "reason"],
        "properties": {
            "field_name": {"type": "string"},
            "source_column": {"type": "string"},
            "transform": {
                "type": "string",
                "enum": sorted(SUPPORTED_DRAFT_TRANSFORMS),
            },
            "default": {"type": "string"},
            "allowed_values": {
                "type": "array",
                "items": {"type": "string"},
            },
            "code_map_entries": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["source", "target"],
                    "properties": {
                        "source": {"type": "string"},
                        "target": {"type": "string"},
                    },
                },
            },
            "reason": {"type": "string"},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["field_hints"],
        "properties": {
            "field_hints": {
                "type": "array",
                "items": entry_schema,
            }
        },
    }


def extract_openai_output_text(payload: object, adapter_id: str = "openai-responses") -> str:
    if not isinstance(payload, dict):
        raise DraftSpecCommandError(f"{adapter_id} output root must be an object")

    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    output = payload.get("output")
    if not isinstance(output, list):
        raise DraftSpecCommandError(f"{adapter_id} output did not contain text")
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for content_item in content:
            if not isinstance(content_item, dict):
                continue
            if content_item.get("type") == "output_text":
                text = content_item.get("text")
                if isinstance(text, str) and text.strip():
                    return text
    raise DraftSpecCommandError(f"{adapter_id} output did not contain output_text")


def extract_openai_chat_completions_output_text(
    payload: object,
    adapter_id: str = "openai-chat-completions",
) -> str:
    if not isinstance(payload, dict):
        raise DraftSpecCommandError(f"{adapter_id} output root must be an object")

    choices = payload.get("choices")
    if not isinstance(choices, list):
        raise DraftSpecCommandError(f"{adapter_id} output did not contain choices")
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    text = item.get("text")
                    if isinstance(text, str) and text.strip():
                        parts.append(text)
            if parts:
                return "".join(parts)
    raise DraftSpecCommandError(f"{adapter_id} output did not contain message content")


def parse_openai_field_hints(
    payload: object,
    adapter_id: str = "openai-responses",
) -> dict[str, dict[str, object]]:
    if not isinstance(payload, dict):
        raise DraftSpecCommandError(f"{adapter_id} JSON must be an object")
    field_hints = payload.get("field_hints")
    if not isinstance(field_hints, list):
        raise DraftSpecCommandError(f"{adapter_id} JSON must include field_hints list")

    normalized: dict[str, dict[str, object]] = {}
    for item in field_hints:
        if not isinstance(item, dict):
            raise DraftSpecCommandError(f"{adapter_id} field_hints entries must be objects")
        field_name = string_or_default(item.get("field_name"), "")
        if not field_name:
            raise DraftSpecCommandError(f"{adapter_id} field_hints entries require field_name")
        hint: dict[str, object] = {}
        source_column = string_or_default(item.get("source_column"), "")
        if source_column:
            hint["source_column"] = source_column
        transform = item.get("transform")
        if isinstance(transform, str):
            hint["transform"] = transform
        if "default" in item:
            hint["default"] = string_or_default(item.get("default"), "")
        allowed_values = item.get("allowed_values")
        if isinstance(allowed_values, list):
            hint["allowed_values"] = [str(value) for value in allowed_values]
        code_map_entries = item.get("code_map_entries")
        if isinstance(code_map_entries, list):
            hint["code_map"] = {
                string_or_default(entry.get("source"), ""): string_or_default(entry.get("target"), "")
                for entry in code_map_entries
                if isinstance(entry, dict)
                and string_or_default(entry.get("source"), "")
                and string_or_default(entry.get("target"), "")
            }
        normalized[field_name] = hint
    return normalized


def merge_field_hints(
    adapter_field_hints: dict[str, dict[str, object]],
    local_field_hints: dict[str, dict[str, object]],
) -> dict[str, dict[str, object]]:
    merged = {field_name: dict(hint) for field_name, hint in adapter_field_hints.items()}
    for field_name, hint in local_field_hints.items():
        merged.setdefault(field_name, {})
        merged[field_name].update(hint)
    return merged


def choose_best_source_column(
    headers: list[str],
    field_name: str,
    source_hint: str,
    explicit_source_columns: list[str],
) -> dict[str, object]:
    if explicit_source_columns:
        return {
            "source_column": explicit_source_columns[0],
            "confidence": 0.99,
            "reason": "explicit hint source_column",
        }

    exact_candidates = [field_name]
    if source_hint:
        exact_candidates.insert(0, source_hint)
    for candidate in exact_candidates:
        for header in headers:
            if header == candidate:
                return {
                    "source_column": header,
                    "confidence": 0.96 if candidate == source_hint else 0.93,
                    "reason": "exact source_hint match" if candidate == source_hint else "exact field match",
                }

    normalized_header_map = {normalize_token(header): header for header in headers}
    if source_hint:
        normalized_hint = normalize_token(source_hint)
        if normalized_hint in normalized_header_map:
            return {
                "source_column": normalized_header_map[normalized_hint],
                "confidence": 0.88,
                "reason": "normalized source_hint match",
            }

    normalized_field_name = normalize_token(field_name)
    if normalized_field_name in normalized_header_map:
        return {
            "source_column": normalized_header_map[normalized_field_name],
            "confidence": 0.82,
            "reason": "normalized field match",
        }

    field_tokens = split_tokens(field_name)
    hint_tokens = split_tokens(source_hint)
    best_header = ""
    best_score = 0.0
    for header in headers:
        header_tokens = split_tokens(header)
        score = token_overlap_score(header_tokens, field_tokens)
        if hint_tokens:
            score = max(score, token_overlap_score(header_tokens, hint_tokens))
        if score > best_score:
            best_header = header
            best_score = score

    if best_header and best_score >= 0.5:
        return {
            "source_column": best_header,
            "confidence": round(0.55 + (best_score * 0.2), 2),
            "reason": "token overlap match",
        }

    return {
        "source_column": "",
        "confidence": 0.0,
        "reason": "no confident source column match",
    }


def choose_transform(
    explicit_transform: object,
    source_column: str,
    code_map: dict[str, str] | None,
    hint_code_map: dict[str, str],
) -> str:
    if isinstance(explicit_transform, str):
        return explicit_transform
    if code_map or hint_code_map:
        return "code_map" if source_column else "literal"
    if source_column:
        return "copy"
    return "literal"


def parse_hint_source_columns(hint: dict[str, object]) -> list[str]:
    source_column = hint.get("source_column")
    if isinstance(source_column, str) and source_column.strip():
        return [source_column.strip()]

    source_columns = hint.get("source_columns")
    if isinstance(source_columns, list):
        normalized = [value.strip() for value in source_columns if isinstance(value, str) and value.strip()]
        if normalized:
            return normalized
    return []


def normalize_allowed_values(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise DraftSpecCommandError("allowed_values hint must be a list")
    normalized = [str(item) for item in value]
    return unique_list(normalized)


def normalize_code_map(value: object) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DraftSpecCommandError("code_map hint must be a mapping")
    return {str(key): str(item) for key, item in value.items()}


def collect_evidence_samples(batch: SourceBatch, source_column: str) -> list[str]:
    if not source_column:
        return []

    samples: list[str] = []
    for _, row in batch.rows:
        value = row.get(source_column, "")
        if value and value not in samples:
            samples.append(value)
        if len(samples) == 3:
            break
    return [redact_text(sample) for sample in samples]


def deduplicate_rules(rules: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[str] = set()
    deduplicated: list[dict[str, object]] = []
    for rule in rules:
        key = json.dumps(rule, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        deduplicated.append(rule)
    return deduplicated


def infer_spec_id(schema: dict[str, object], out_path: Path) -> str:
    schema_id = schema.get("schema_id")
    if isinstance(schema_id, str) and schema_id.strip():
        return slugify(schema_id.replace("_target", "").replace("-target", "")) + "_draft"
    return slugify(out_path.stem) or "draft_spec"


def infer_target_table(schema: dict[str, object]) -> str:
    target = schema.get("target")
    if not isinstance(target, dict):
        raise DraftSpecCommandError("schema.target must be a mapping")
    schema_name = string_or_default(target.get("schema"), "")
    table_name = string_or_default(target.get("table"), "")
    if not schema_name or not table_name:
        raise DraftSpecCommandError("schema.target.schema and schema.target.table must be non-empty strings")
    return f"{schema_name}.{table_name}"


def build_source_block(project_dir: Path, batch: SourceBatch) -> dict[str, object]:
    payload: dict[str, object] = {
        "path": render_path_for_project(project_dir, batch.source_path),
        "type": batch.source_type,
    }
    if batch.sheet_name:
        payload["sheet"] = batch.sheet_name
    return payload


def render_path_for_project(project_dir: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(project_dir.resolve()))
    except ValueError:
        return str(path.resolve())


def slugify(value: str) -> str:
    normalized = normalize_token(value)
    return normalized or "draft_spec"


def normalize_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def split_tokens(value: str) -> set[str]:
    normalized = normalize_token(value)
    if not normalized:
        return set()
    return {token for token in normalized.split("_") if token}


def token_overlap_score(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    overlap = left.intersection(right)
    if not overlap:
        return 0.0
    return len(overlap) / max(len(left), len(right))


def choose_header(headers: list[str], candidates: set[str]) -> str | None:
    normalized_candidates = {normalize_token(candidate) for candidate in candidates}
    for header in headers:
        if normalize_token(header) in normalized_candidates:
            return header
    return None


def unique_list(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


register_draft_adapter("heuristic-bootstrap", run_heuristic_adapter)
register_draft_adapter("openai-chat-completions", run_openai_chat_completions_adapter)
register_draft_adapter("openai-responses", run_openai_responses_adapter)
