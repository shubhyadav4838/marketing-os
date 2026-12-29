"""CLI for initializing Marketing OS runs and atomically updating state.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pydantic import ValidationError

from core.schemas import (
    STAGE_FOLDERS,
    STAGE_ORDER,
    RunRequest,
    RunState,
    StageRecord,
)

RUNS_DIR = REPO_ROOT / "runs"
VALID_GATES = ("stage_3_direction_approved", "final_render_approved", "publish_approved")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text atomically via sibling temp file and os.replace."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _validate_run_id_segment(run_id: str) -> str:
    if not run_id or any(sep in run_id for sep in ("/", "\\", "..")):
        raise ValueError(f"Invalid run_id '{run_id}': must be a single safe folder name")
    return run_id


def _next_run_id(runs_dir: Path, client: str) -> str:
    base = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{client}"
    candidate = base
    suffix = 2
    while (runs_dir / candidate).exists():
        candidate = f"{base}_{suffix:02d}"
        suffix += 1
    return candidate


def _next_active_stage(stages: dict[str, StageRecord]) -> str:
    for stage in STAGE_ORDER:
        record = stages.get(stage)
        if record is None or record.status in ("pending", "in_progress"):
            return stage
    return "completed"


def init_run(
    *,
    client: str,
    target_format: str,
    research_mode: str = "research",
    visual_engine: str = "standard",
    ref_urls: list[str] | None = None,
    goal: str = "",
    channel: str = "instagram",
    render_mode: str = "draft",
    angle_override: str | None = None,
    run_id: str | None = None,
    runs_dir: Path = RUNS_DIR,
) -> dict[str, str]:
    """Initialize a run workspace with validated request.json and state.json."""
    resolved_id = _validate_run_id_segment(run_id) if run_id else _next_run_id(runs_dir, client)
    run_dir = runs_dir / resolved_id
    if run_dir.exists():
        raise FileExistsError(f"Run directory already exists: {run_dir}")

    # Validate inputs before creating any directory on disk.
    request = RunRequest(
        run_id=resolved_id,
        client=client,
        channel=channel,
        target_format=target_format,  # type: ignore[arg-type]
        research_mode=research_mode,  # type: ignore[arg-type]
        visual_engine=visual_engine,  # type: ignore[arg-type]
        render_mode=render_mode,  # type: ignore[arg-type]
        goal=goal,
        reference_urls=ref_urls or [],
        angle_override=angle_override,
    )

    now = _utc_now()
    stages: dict[str, StageRecord] = {stage: StageRecord() for stage in STAGE_ORDER}
    if request.research_mode == "research":
        stages["video-reverse-engineer"] = StageRecord(
            status="skipped",
            updated_at=now,
            notes="Skipped because research_mode=research",
        )
    elif request.research_mode == "reverse_engineer":
        stages["ig-researcher"] = StageRecord(
            status="skipped",
            updated_at=now,
            notes="Skipped because research_mode=reverse_engineer",
        )

    if request.visual_engine == "standard":
        stages["threejs-animator"] = StageRecord(
            status="skipped",
            updated_at=now,
            notes="Skipped because visual_engine=standard",
        )

    state = RunState(
        run_id=resolved_id,
        client=client,
        current_stage=_next_active_stage(stages),
        stages=stages,
    )

    run_dir.mkdir(parents=True, exist_ok=False)
    for stage_folder in STAGE_FOLDERS:
        (run_dir / stage_folder).mkdir(parents=True, exist_ok=True)

    request_path = run_dir / "request.json"
    state_path = run_dir / "state.json"
    _atomic_write_text(request_path, request.model_dump_json(indent=2) + "\n")
    _atomic_write_text(state_path, state.model_dump_json(indent=2) + "\n")

    return {
        "run_id": resolved_id,
        "run_dir": run_dir.as_posix(),
        "request_path": request_path.as_posix(),
        "state_path": state_path.as_posix(),
    }


def update_run(
    *,
    run_id: str,
    stage: str,
    status: str,
    artifacts: list[str] | None = None,
    notes: str | None = None,
    runs_dir: Path = RUNS_DIR,
) -> dict[str, object]:
    """Atomically update a stage record in runs/<run_id>/state.json."""
    resolved_id = _validate_run_id_segment(run_id)
    if stage not in STAGE_ORDER:
        raise ValueError(f"Invalid stage '{stage}': expected one of {', '.join(STAGE_ORDER)}")

    state_path = runs_dir / resolved_id / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"Run state not found: {state_path}")

    state = RunState.model_validate_json(state_path.read_text(encoding="utf-8-sig"))
    entry = state.stages.get(stage, StageRecord())

    merged_artifacts = list(entry.artifacts)
    for item in artifacts or []:
        normalized = item.replace("\\", "/")
        if normalized not in merged_artifacts:
            merged_artifacts.append(normalized)

    updated_entry = StageRecord(
        status=status,  # type: ignore[arg-type]
        artifacts=merged_artifacts,
        updated_at=_utc_now(),
        notes=notes if notes is not None else entry.notes,
    )
    state.stages[stage] = updated_entry
    state.current_stage = (
        stage if status in ("in_progress", "blocked") else _next_active_stage(state.stages)
    )

    validated = RunState.model_validate(state.model_dump())
    _atomic_write_text(state_path, validated.model_dump_json(indent=2) + "\n")

    return {
        "run_id": resolved_id,
        "stage": stage,
        "status": updated_entry.status,
        "current_stage": validated.current_stage,
        "artifacts": updated_entry.artifacts,
        "notes": updated_entry.notes,
        "updated_at": updated_entry.updated_at,
        "state_path": state_path.as_posix(),
    }


def approve_gate(
    *,
    run_id: str,
    gate: str,
    runs_dir: Path = RUNS_DIR,
) -> dict[str, object]:
    """Record explicit human approval for a mandatory pipeline gate."""
    resolved_id = _validate_run_id_segment(run_id)
    if gate not in VALID_GATES:
        raise ValueError(f"Invalid gate '{gate}': expected one of {', '.join(VALID_GATES)}")

    state_path = runs_dir / resolved_id / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"Run state not found: {state_path}")

    state = RunState.model_validate_json(state_path.read_text(encoding="utf-8-sig"))
    setattr(state.approval_gates, gate, True)

    validated = RunState.model_validate(state.model_dump())
    _atomic_write_text(state_path, validated.model_dump_json(indent=2) + "\n")

    return {
        "run_id": resolved_id,
        "gate": gate,
        "approved": True,
        "approval_gates": validated.approval_gates.model_dump(),
        "state_path": state_path.as_posix(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing OS run state manager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a new run workspace")
    p_init.add_argument("--client", required=True, help="Lowercase kebab-case client slug")
    p_init.add_argument(
        "--format",
        dest="target_format",
        required=True,
        choices=("reel", "carousel", "single_post"),
        help="Target content format",
    )
    p_init.add_argument(
        "--research-mode",
        default="research",
        choices=("research", "reverse_engineer", "both"),
        help="Stage 2 research routing (default: research)",
    )
    p_init.add_argument(
        "--visual-engine",
        default="standard",
        choices=("standard", "threejs_3d", "hybrid"),
        help="Stage 4 visual engine routing (default: standard)",
    )
    p_init.add_argument("--channel", default="instagram", help="Channel slice (default: instagram)")
    p_init.add_argument(
        "--render-mode",
        default="draft",
        choices=("draft", "final"),
        help="Render mode (default: draft)",
    )
    p_init.add_argument("--goal", default="", help="Campaign or content goal")
    p_init.add_argument(
        "--ref-url",
        dest="ref_urls",
        action="append",
        default=[],
        help="Reference URL (repeatable)",
    )
    p_init.add_argument("--angle-override", default=None, help="Optional angle ID override")
    p_init.add_argument("--run-id", default=None, help="Optional explicit run_id")

    p_upd = sub.add_parser("update", help="Atomically update a stage in runs/<run_id>/state.json")
    p_upd.add_argument("--run-id", required=True, help="Run ID to update")
    p_upd.add_argument("--stage", required=True, choices=STAGE_ORDER, help="Subagent stage key")
    p_upd.add_argument(
        "--status",
        required=True,
        choices=("pending", "in_progress", "done", "done_with_fallback", "blocked", "skipped"),
        help="New stage status",
    )
    p_upd.add_argument(
        "--artifact",
        dest="artifacts",
        action="append",
        default=[],
        help="Artifact path produced by this stage (repeatable)",
    )
    p_upd.add_argument("--notes", default=None, help="Optional status or handoff notes")

    p_app = sub.add_parser("approve", help="Record explicit human approval for a gate")
    p_app.add_argument("--run-id", required=True, help="Run ID to approve")
    p_app.add_argument("--gate", required=True, choices=VALID_GATES, help="Approval gate name")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            result = init_run(
                client=args.client,
                target_format=args.target_format,
                research_mode=args.research_mode,
                visual_engine=args.visual_engine,
                ref_urls=args.ref_urls,
                goal=args.goal,
                channel=args.channel,
                render_mode=args.render_mode,
                angle_override=args.angle_override,
                run_id=args.run_id,
            )
        elif args.command == "update":
            result = update_run(
                run_id=args.run_id,
                stage=args.stage,
                status=args.status,
                artifacts=args.artifacts,
                notes=args.notes,
            )
        else:
            result = approve_gate(run_id=args.run_id, gate=args.gate)
    except (ValueError, FileExistsError, FileNotFoundError, ValidationError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
