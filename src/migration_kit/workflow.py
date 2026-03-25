from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .validator import load_yaml_document, resolve_path, string_or_default, utc_now


class WorkflowCommandError(Exception):
    """Raised when workflow harness commands cannot complete safely."""


@dataclass(slots=True)
class WorkflowResult:
    run_id: str
    workflow_id: str
    policy_id: str
    state_path: Path
    current_cycle: int
    current_stage_id: str
    status: str
    last_decision: str | None
    completed_stage_id: str | None = None
    current_phase_id: str | None = None
    current_phase_title: str | None = None
    completed_phase_id: str | None = None
    roadmap_path: Path | None = None
    total_phase_count: int | None = None

    def to_summary(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "workflow_id": self.workflow_id,
            "policy_id": self.policy_id,
            "state_path": str(self.state_path),
            "current_cycle": self.current_cycle,
            "current_stage_id": self.current_stage_id,
            "status": self.status,
            "last_decision": self.last_decision,
            "completed_stage_id": self.completed_stage_id,
            "current_phase_id": self.current_phase_id,
            "current_phase_title": self.current_phase_title,
            "completed_phase_id": self.completed_phase_id,
            "roadmap_path": str(self.roadmap_path) if self.roadmap_path else None,
            "total_phase_count": self.total_phase_count,
        }


def initialize_workflow(
    project_dir: Path,
    policy_path: Path,
    goal: str,
    out_dir: Path,
    run_id: str,
    roadmap_path: Path | None = None,
) -> WorkflowResult:
    resolved_project_dir = project_dir.resolve()
    resolved_policy_path = resolve_path(resolved_project_dir, policy_path)
    policy = load_policy(resolved_policy_path)
    ordered_stage_ids = read_ordered_stage_ids(policy)
    stage_map = build_stage_map(policy)
    loop_settings = read_loop_settings(policy)
    semantics = read_policy_semantics(policy, ordered_stage_ids, stage_map, loop_settings)
    first_stage_id = ordered_stage_ids[0]
    resolved_roadmap_path: Path | None = None
    roadmap_state: dict[str, object] | None = None
    current_phase_id: str | None = None
    current_phase_title: str | None = None
    total_phase_count: int | None = None
    if roadmap_path is not None:
        resolved_roadmap_path = resolve_path(resolved_project_dir, roadmap_path)
        roadmap_state = build_roadmap_state(resolved_roadmap_path)
        current_phase = roadmap_state["phases"][0]
        current_phase_id = string_or_default(current_phase.get("id"), "")
        current_phase_title = string_or_default(current_phase.get("title"), "")
        total_phase_count = len(roadmap_state["phases"])

    resolved_out_dir = resolve_path(resolved_project_dir, out_dir)
    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    events_dir = resolved_out_dir / "events"
    events_dir.mkdir(parents=True, exist_ok=True)

    workflow_id = string_or_default(policy.get("workflow_id"), resolved_out_dir.name or "workflow")
    policy_id = string_or_default(policy.get("policy_id"), "unknown-policy")
    state_path = resolved_out_dir / "workflow-state.json"
    state = {
        "workflow_id": workflow_id,
        "policy_id": policy_id,
        "policy_path": str(resolved_policy_path),
        "goal": goal,
        "status": "active",
        "current_cycle": 1,
        "current_stage_id": first_stage_id,
        "last_decision": None,
        "history": [],
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }
    if roadmap_state is not None:
        state["roadmap"] = roadmap_state
    write_json(state_path, state)

    event = {
        "event_type": "workflow_initialized",
        "timestamp": utc_now(),
        "run_id": run_id,
        "workflow_id": workflow_id,
        "policy_id": policy_id,
        "current_cycle": 1,
        "current_stage_id": first_stage_id,
        "goal": goal,
    }
    if resolved_roadmap_path is not None:
        event["roadmap_path"] = str(resolved_roadmap_path)
        event["current_phase_id"] = current_phase_id
    write_json(events_dir / event_file_name(1, first_stage_id, "initialized"), event)
    return WorkflowResult(
        run_id=run_id,
        workflow_id=workflow_id,
        policy_id=policy_id,
        state_path=state_path,
        current_cycle=1,
        current_stage_id=first_stage_id,
        status="active",
        last_decision=None,
        current_phase_id=current_phase_id,
        current_phase_title=current_phase_title,
        roadmap_path=resolved_roadmap_path,
        total_phase_count=total_phase_count,
    )


def advance_workflow(
    project_dir: Path,
    workflow_dir: Path,
    summary: str,
    decision: str | None,
    note: str,
    artifacts: list[str],
    run_id: str,
) -> WorkflowResult:
    resolved_project_dir = project_dir.resolve()
    resolved_workflow_dir = resolve_path(resolved_project_dir, workflow_dir)
    state_path = resolved_workflow_dir / "workflow-state.json"
    state = load_state(state_path)

    if state["status"] != "active":
        raise WorkflowCommandError(f"workflow is not active: {state['status']}")

    policy = load_policy(Path(state["policy_path"]))
    stage_map = build_stage_map(policy)
    ordered_stage_ids = read_ordered_stage_ids(policy)
    loop_settings = read_loop_settings(policy)
    semantics = read_policy_semantics(policy, ordered_stage_ids, stage_map, loop_settings)
    current_stage_id = string_or_default(state.get("current_stage_id"), "")
    if current_stage_id not in stage_map:
        raise WorkflowCommandError(f"current stage '{current_stage_id}' is not declared in policy")

    allowed_decisions = stage_map[current_stage_id].get("allowed_decisions", [])
    normalized_decision = normalize_decision(decision)
    if allowed_decisions and normalized_decision and normalized_decision not in allowed_decisions:
        raise WorkflowCommandError(
            f"decision '{normalized_decision}' is not allowed for stage '{current_stage_id}'"
        )

    current_cycle = int(state.get("current_cycle", 1))
    completed_stage_id = current_stage_id
    completed_phase_id: str | None = None
    next_cycle = current_cycle
    next_stage_id = current_stage_id
    next_status = "active"
    roadmap = state.get("roadmap")
    roadmap_state = roadmap if isinstance(roadmap, dict) else None
    roadmap_info = read_roadmap_progress(roadmap_state)

    if normalized_decision in loop_settings["complete_on_decisions"]:
        if roadmap_info is not None and current_stage_id == semantics["phase_completion_stage_id"]:
            completed_phase_id = roadmap_info["current_phase_id"]
            if roadmap_info["is_last_phase"]:
                next_status = "completed"
            else:
                next_status = "active"
                next_cycle = current_cycle + 1
                next_stage_id = loop_settings["reentry_stage_id"]
                advance_roadmap_phase(state)
        else:
            next_status = "completed"
    elif normalized_decision in loop_settings["blocked_on_decisions"]:
        next_status = "blocked"
    elif normalized_decision in loop_settings["loop_on_decisions"]:
        next_cycle = current_cycle + 1
        next_stage_id = loop_settings["reentry_stage_id"]
    else:
        next_stage_id = next_stage_in_order(ordered_stage_ids, current_stage_id)

    history_entry = {
        "cycle": current_cycle,
        "stage_id": current_stage_id,
        "summary": summary,
        "decision": normalized_decision,
        "note": note,
        "artifacts": artifacts,
        "completed_at": utc_now(),
    }
    if roadmap_info is not None:
        history_entry["phase_id"] = roadmap_info["current_phase_id"]
    state["history"].append(history_entry)
    state["current_cycle"] = next_cycle
    state["last_decision"] = normalized_decision
    state["updated_at"] = utc_now()
    state["status"] = next_status
    if next_status == "active":
        state["current_stage_id"] = next_stage_id
    write_json(state_path, state)

    updated_roadmap_info = read_roadmap_progress(state.get("roadmap"))

    event = {
        "event_type": "workflow_advanced",
        "timestamp": utc_now(),
        "run_id": run_id,
        "workflow_id": state["workflow_id"],
        "policy_id": state["policy_id"],
        "completed_stage_id": completed_stage_id,
        "completed_cycle": current_cycle,
        "decision": normalized_decision,
        "next_stage_id": state["current_stage_id"],
        "next_cycle": state["current_cycle"],
        "status": state["status"],
        "summary": summary,
        "note": note,
        "artifacts": artifacts,
    }
    if completed_phase_id:
        event["completed_phase_id"] = completed_phase_id
    if updated_roadmap_info is not None:
        event["current_phase_id"] = updated_roadmap_info["current_phase_id"]
    write_json(
        resolved_workflow_dir / "events" / event_file_name(current_cycle, completed_stage_id, "advanced"),
        event,
    )
    return WorkflowResult(
        run_id=run_id,
        workflow_id=state["workflow_id"],
        policy_id=state["policy_id"],
        state_path=state_path,
        current_cycle=int(state["current_cycle"]),
        current_stage_id=string_or_default(state["current_stage_id"], completed_stage_id),
        status=string_or_default(state["status"], "active"),
        last_decision=normalized_decision,
        completed_stage_id=completed_stage_id,
        current_phase_id=updated_roadmap_info["current_phase_id"] if updated_roadmap_info else None,
        current_phase_title=updated_roadmap_info["current_phase_title"] if updated_roadmap_info else None,
        completed_phase_id=completed_phase_id,
        roadmap_path=Path(state["roadmap"]["roadmap_path"]) if updated_roadmap_info else None,
        total_phase_count=updated_roadmap_info["total_phase_count"] if updated_roadmap_info else None,
    )


def workflow_status(project_dir: Path, workflow_dir: Path, run_id: str) -> WorkflowResult:
    resolved_project_dir = project_dir.resolve()
    resolved_workflow_dir = resolve_path(resolved_project_dir, workflow_dir)
    state_path = resolved_workflow_dir / "workflow-state.json"
    state = load_state(state_path)
    roadmap_info = read_roadmap_progress(state.get("roadmap"))
    return WorkflowResult(
        run_id=run_id,
        workflow_id=state["workflow_id"],
        policy_id=state["policy_id"],
        state_path=state_path,
        current_cycle=int(state["current_cycle"]),
        current_stage_id=string_or_default(state["current_stage_id"], "unknown"),
        status=string_or_default(state["status"], "unknown"),
        last_decision=normalize_decision(state.get("last_decision")),
        current_phase_id=roadmap_info["current_phase_id"] if roadmap_info else None,
        current_phase_title=roadmap_info["current_phase_title"] if roadmap_info else None,
        roadmap_path=Path(state["roadmap"]["roadmap_path"]) if roadmap_info else None,
        total_phase_count=roadmap_info["total_phase_count"] if roadmap_info else None,
    )


def advance_workflow_stage(
    project_dir: Path,
    workflow_dir: Path,
    expected_stage_id: str,
    summary: str,
    decision: str | None,
    note: str,
    artifacts: list[str],
    run_id: str,
) -> WorkflowResult:
    status = workflow_status(project_dir=project_dir, workflow_dir=workflow_dir, run_id=run_id)
    if status.current_stage_id != expected_stage_id:
        raise WorkflowCommandError(
            f"workflow stage mismatch: expected '{expected_stage_id}' but current stage is '{status.current_stage_id}'"
        )
    if status.status != "active":
        raise WorkflowCommandError(f"workflow is not active: {status.status}")
    return advance_workflow(
        project_dir=project_dir,
        workflow_dir=workflow_dir,
        summary=summary,
        decision=decision,
        note=note,
        artifacts=artifacts,
        run_id=run_id,
    )


def load_workflow_semantics(project_dir: Path, workflow_dir: Path) -> dict[str, str]:
    resolved_project_dir = project_dir.resolve()
    resolved_workflow_dir = resolve_path(resolved_project_dir, workflow_dir)
    state = load_state(resolved_workflow_dir / "workflow-state.json")
    policy = load_policy(Path(state["policy_path"]))
    ordered_stage_ids = read_ordered_stage_ids(policy)
    stage_map = build_stage_map(policy)
    loop_settings = read_loop_settings(policy)
    return read_policy_semantics(policy, ordered_stage_ids, stage_map, loop_settings)


def load_policy(path: Path) -> dict[str, object]:
    if not path.exists():
        raise WorkflowCommandError(f"policy file not found: {path}")
    payload = load_yaml_document(path)
    if not isinstance(payload, dict):
        raise WorkflowCommandError("policy root must be a mapping")
    if "stages" not in payload or "loop" not in payload:
        raise WorkflowCommandError("policy must include stages and loop")
    return payload


def load_state(path: Path) -> dict[str, object]:
    if not path.exists():
        raise WorkflowCommandError(f"workflow state not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise WorkflowCommandError("workflow state root must be an object")
    history = payload.get("history")
    if not isinstance(history, list):
        raise WorkflowCommandError("workflow state history must be a list")
    return payload


def build_roadmap_state(path: Path) -> dict[str, object]:
    if not path.exists():
        raise WorkflowCommandError(f"roadmap file not found: {path}")
    phases = parse_roadmap_phases(path)
    if not phases:
        raise WorkflowCommandError("roadmap must declare at least one phase heading")
    return {
        "roadmap_path": str(path),
        "phase_index": 0,
        "phases": phases,
    }


def parse_roadmap_phases(path: Path) -> list[dict[str, object]]:
    phase_header_pattern = re.compile(r"^##\s+Phase\s+(\d+)\.\s+(.+?)\s*$")
    completion_header = "완료 기준:"
    phases: list[dict[str, object]] = []
    current_phase: dict[str, object] | None = None
    collecting_completion = False

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        header_match = phase_header_pattern.match(raw_line)
        if header_match:
            if current_phase is not None:
                phases.append(current_phase)
            phase_number = header_match.group(1)
            phase_title = header_match.group(2).strip()
            current_phase = {
                "id": f"phase-{int(phase_number):02d}",
                "title": phase_title,
                "completion_criteria": [],
            }
            collecting_completion = False
            continue

        if current_phase is None:
            continue

        if raw_line.startswith("## "):
            phases.append(current_phase)
            current_phase = None
            collecting_completion = False
            continue

        stripped = raw_line.strip()
        if stripped == completion_header:
            collecting_completion = True
            continue

        if collecting_completion and stripped.startswith("- "):
            current_phase["completion_criteria"].append(stripped[2:].strip())
            continue

        if collecting_completion and stripped:
            collecting_completion = False

    if current_phase is not None:
        phases.append(current_phase)
    return phases


def read_roadmap_progress(roadmap: object) -> dict[str, object] | None:
    if not isinstance(roadmap, dict):
        return None
    phases = roadmap.get("phases")
    if not isinstance(phases, list) or not phases:
        raise WorkflowCommandError("workflow roadmap phases must be a non-empty list")
    phase_index = roadmap.get("phase_index")
    if not isinstance(phase_index, int):
        raise WorkflowCommandError("workflow roadmap phase_index must be an integer")
    if phase_index < 0 or phase_index >= len(phases):
        raise WorkflowCommandError("workflow roadmap phase_index is out of range")
    current_phase = phases[phase_index]
    if not isinstance(current_phase, dict):
        raise WorkflowCommandError("workflow roadmap phase entries must be mappings")
    return {
        "current_phase_id": string_or_default(current_phase.get("id"), ""),
        "current_phase_title": string_or_default(current_phase.get("title"), ""),
        "total_phase_count": len(phases),
        "is_last_phase": phase_index == len(phases) - 1,
    }


def advance_roadmap_phase(state: dict[str, object]) -> None:
    roadmap = state.get("roadmap")
    roadmap_info = read_roadmap_progress(roadmap)
    if roadmap_info is None:
        return
    roadmap_dict = state["roadmap"]
    if not isinstance(roadmap_dict, dict):
        raise WorkflowCommandError("workflow roadmap must be a mapping")
    phases = roadmap_dict.get("phases")
    if not isinstance(phases, list):
        raise WorkflowCommandError("workflow roadmap phases must be a list")
    phase_index = roadmap_dict.get("phase_index")
    if not isinstance(phase_index, int):
        raise WorkflowCommandError("workflow roadmap phase_index must be an integer")
    if phase_index >= len(phases) - 1:
        return
    roadmap_dict["phase_index"] = phase_index + 1


def read_ordered_stage_ids(policy: dict[str, object]) -> list[str]:
    loop = policy.get("loop")
    if not isinstance(loop, dict):
        raise WorkflowCommandError("policy.loop must be a mapping")
    ordered_stage_ids = loop.get("ordered_stage_ids")
    if not isinstance(ordered_stage_ids, list) or not ordered_stage_ids:
        raise WorkflowCommandError("policy.loop.ordered_stage_ids must be a non-empty list")
    stage_ids = [string_or_default(stage_id, "") for stage_id in ordered_stage_ids]
    if any(not stage_id for stage_id in stage_ids):
        raise WorkflowCommandError("policy.loop.ordered_stage_ids must contain non-empty stage ids")
    return stage_ids


def read_loop_settings(policy: dict[str, object]) -> dict[str, object]:
    loop = policy.get("loop")
    if not isinstance(loop, dict):
        raise WorkflowCommandError("policy.loop must be a mapping")
    reentry_stage_id = string_or_default(loop.get("reentry_stage_id"), "")
    if not reentry_stage_id:
        raise WorkflowCommandError("policy.loop.reentry_stage_id must be provided")
    return {
        "reentry_stage_id": reentry_stage_id,
        "complete_on_decisions": normalized_decisions(loop.get("complete_on_decisions")),
        "loop_on_decisions": normalized_decisions(loop.get("loop_on_decisions")),
        "blocked_on_decisions": normalized_decisions(loop.get("blocked_on_decisions")),
    }


def read_policy_semantics(
    policy: dict[str, object],
    ordered_stage_ids: list[str],
    stage_map: dict[str, dict[str, object]],
    loop_settings: dict[str, object],
) -> dict[str, str]:
    semantics = policy.get("semantics")
    semantics_map = semantics if isinstance(semantics, dict) else {}

    inspect_stage_id = semantic_stage_id(
        semantics_map,
        "inspect_stage_id",
        "inspect" if "inspect" in stage_map else ordered_stage_ids[-1],
        stage_map,
    )
    defaults = {
        "plan_stage_id": "plan" if "plan" in stage_map else ordered_stage_ids[0],
        "review_stage_id": "review" if "review" in stage_map else ordered_stage_ids[min(1, len(ordered_stage_ids) - 1)],
        "work_stage_id": "work" if "work" in stage_map else ordered_stage_ids[max(0, len(ordered_stage_ids) - 2)],
        "inspect_stage_id": inspect_stage_id,
        "phase_completion_stage_id": inspect_stage_id,
    }
    output: dict[str, str] = {}
    for key, default_value in defaults.items():
        output[key] = semantic_stage_id(semantics_map, key, default_value, stage_map)

    output["ready_decision"] = semantic_decision(
        semantics_map,
        "ready_decision",
        "ready",
    )
    output["revise_decision"] = semantic_decision(
        semantics_map,
        "revise_decision",
        first_sorted_decision(loop_settings["loop_on_decisions"], "revise"),
    )
    output["pass_decision"] = semantic_decision(
        semantics_map,
        "pass_decision",
        first_sorted_decision(loop_settings["complete_on_decisions"], "pass"),
    )
    output["blocked_decision"] = semantic_decision(
        semantics_map,
        "blocked_decision",
        first_sorted_decision(loop_settings["blocked_on_decisions"], "blocked"),
    )
    return output


def build_stage_map(policy: dict[str, object]) -> dict[str, dict[str, object]]:
    stages = policy.get("stages")
    if not isinstance(stages, list) or not stages:
        raise WorkflowCommandError("policy.stages must be a non-empty list")
    stage_map: dict[str, dict[str, object]] = {}
    for stage in stages:
        if not isinstance(stage, dict):
            raise WorkflowCommandError("policy.stages entries must be mappings")
        stage_id = string_or_default(stage.get("id"), "")
        if not stage_id:
            raise WorkflowCommandError("policy stages require id")
        if stage_id in stage_map:
            raise WorkflowCommandError(f"duplicate stage id in policy: {stage_id}")
        stage_map[stage_id] = stage
    return stage_map


def semantic_stage_id(
    semantics_map: dict[str, object],
    key: str,
    default_value: str,
    stage_map: dict[str, dict[str, object]],
) -> str:
    stage_id = string_or_default(semantics_map.get(key), default_value)
    if stage_id not in stage_map:
        raise WorkflowCommandError(f"policy.semantics.{key} '{stage_id}' is not declared in policy.stages")
    return stage_id


def semantic_decision(semantics_map: dict[str, object], key: str, default_value: str) -> str:
    decision = normalize_decision(semantics_map.get(key))
    return decision or default_value


def first_sorted_decision(decisions: object, fallback: str) -> str:
    if not isinstance(decisions, set) or not decisions:
        return fallback
    return sorted(decisions)[0]


def next_stage_in_order(ordered_stage_ids: list[str], current_stage_id: str) -> str:
    try:
        index = ordered_stage_ids.index(current_stage_id)
    except ValueError as exc:
        raise WorkflowCommandError(f"stage '{current_stage_id}' is not in ordered_stage_ids") from exc
    if index == len(ordered_stage_ids) - 1:
        return ordered_stage_ids[0]
    return ordered_stage_ids[index + 1]


def normalized_decisions(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {normalize_decision(item) for item in value if normalize_decision(item)}


def normalize_decision(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    return None


def event_file_name(cycle: int, stage_id: str, suffix: str) -> str:
    timestamp = utc_now().replace(":", "").replace("-", "")
    return f"cycle-{cycle:02d}-{stage_id}-{suffix}-{timestamp}.json"


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def print_workflow_summary(result: WorkflowResult) -> None:
    print(f"run_id={result.run_id}")
    print(f"workflow_id={result.workflow_id}")
    print(f"policy_id={result.policy_id}")
    print(f"status={result.status}")
    print(f"current_cycle={result.current_cycle}")
    print(f"current_stage_id={result.current_stage_id}")
    if result.current_phase_id:
        print(f"current_phase_id={result.current_phase_id}")
    if result.current_phase_title:
        print(f"current_phase_title={result.current_phase_title}")
    if result.completed_phase_id:
        print(f"completed_phase_id={result.completed_phase_id}")
    if result.total_phase_count is not None:
        print(f"total_phase_count={result.total_phase_count}")
    if result.completed_stage_id:
        print(f"completed_stage_id={result.completed_stage_id}")
    if result.last_decision:
        print(f"last_decision={result.last_decision}")
    if result.roadmap_path:
        print(f"roadmap_path={result.roadmap_path}")
    print(f"state_path={result.state_path}")
