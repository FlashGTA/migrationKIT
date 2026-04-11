from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .dry_run import SourceBatch


class DraftAdapterError(Exception):
    """Raised when a requested draft adapter is not available."""


@dataclass(slots=True)
class DraftAdapterContext:
    batch: SourceBatch
    schema_fields: list[dict[str, object]]
    hints_by_field: dict[str, dict[str, object]]
    code_maps_by_field: dict[str, dict[str, str]]
    spec_id: str
    created_at: str
    requested_model: str | None
    adapter_model: str | None


@dataclass(slots=True)
class DraftAdapterResult:
    adapter_id: str
    model_label: str
    model_resolution_source: str
    suggestions: list[dict[str, object]]
    unmatched_field_count: int


@dataclass(slots=True)
class DraftAdapterSelection:
    adapter_id: str
    requested_model: str | None
    adapter_model: str | None


DraftAdapterHandler = Callable[[DraftAdapterContext], DraftAdapterResult]

_ADAPTERS: dict[str, DraftAdapterHandler] = {}
_ALIASES: dict[str, str] = {
    "heuristic": "heuristic-bootstrap",
    "local-heuristic": "heuristic-bootstrap",
    "openai-chat": "openai-chat-completions",
}


def register_draft_adapter(adapter_id: str, handler: DraftAdapterHandler) -> None:
    normalized_adapter_id = normalize_registry_adapter_id(adapter_id)
    existing_handler = _ADAPTERS.get(normalized_adapter_id)
    if existing_handler is not None and existing_handler is not handler:
        raise DraftAdapterError(
            f"draft adapter '{normalized_adapter_id}' is already registered with a different handler"
        )
    _ADAPTERS[normalized_adapter_id] = handler


def list_registered_adapter_ids() -> list[str]:
    return sorted(_ADAPTERS)


def list_adapter_aliases() -> dict[str, str]:
    return dict(sorted(_ALIASES.items()))


def resolve_draft_adapter(requested_model: str | None) -> tuple[DraftAdapterSelection, DraftAdapterHandler]:
    selection = normalize_adapter_selection(requested_model)
    adapter_id = selection.adapter_id
    handler = _ADAPTERS.get(adapter_id)
    if handler is None:
        available = ", ".join(list_registered_adapter_ids())
        aliases = ", ".join(f"{alias}->{target}" for alias, target in list_adapter_aliases().items())
        raise DraftAdapterError(
            f"unknown draft adapter '{adapter_id}'; available adapters: {available}; aliases: {aliases}"
        )
    return selection, handler


def normalize_adapter_selection(requested_model: str | None) -> DraftAdapterSelection:
    if not isinstance(requested_model, str) or not requested_model.strip():
        return DraftAdapterSelection(
            adapter_id="heuristic-bootstrap",
            requested_model=requested_model,
            adapter_model=None,
        )

    raw_value = requested_model.strip()
    adapter_id = raw_value
    adapter_model: str | None = None
    if ":" in raw_value:
        adapter_id, adapter_model = raw_value.split(":", 1)
        adapter_id = adapter_id.strip()
        adapter_model = adapter_model.strip() or None

    normalized_adapter_id = _ALIASES.get(adapter_id.lower(), adapter_id.lower())
    return DraftAdapterSelection(
        adapter_id=normalized_adapter_id,
        requested_model=requested_model,
        adapter_model=adapter_model,
    )


def normalize_registry_adapter_id(adapter_id: str) -> str:
    normalized_adapter_id = adapter_id.strip().lower()
    if not normalized_adapter_id:
        raise DraftAdapterError("draft adapter id must be a non-empty string")
    return normalized_adapter_id
