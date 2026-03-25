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
}


def register_draft_adapter(adapter_id: str, handler: DraftAdapterHandler) -> None:
    _ADAPTERS[adapter_id] = handler


def resolve_draft_adapter(requested_model: str | None) -> tuple[DraftAdapterSelection, DraftAdapterHandler]:
    selection = normalize_adapter_selection(requested_model)
    adapter_id = selection.adapter_id
    handler = _ADAPTERS.get(adapter_id)
    if handler is None:
        available = ", ".join(sorted(_ADAPTERS))
        raise DraftAdapterError(
            f"unknown draft adapter '{adapter_id}'; available adapters: {available}"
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
