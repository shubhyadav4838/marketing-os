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

from core.schemas import DEFAULT_STAGES, RunRequest, RunState, StageEntry

RUNS_DIR = REPO_ROOT / "runs"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_text(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _validate_run_id_segment(run_id: str) -> str:
    if not run_id or any(sep in run_id for sep in ("/", "\\", "..")):
        raise ValueError(f"Invalid run_id '{run_id}': must be a single safe folder name")
    return run_id


def _next_run_id(runs_dir: Path) -> str:
    base = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    candidate = base
    suffix = 2
    while (runs_dir / candidate).exists():
        candidate = f"{base}_{suffix:02d}"
        suffix += 1
    return candidate


def init_run(
    *,
    client: str,
    target_format: str,
    ref_urls: list[str] | None = None,
    goal: str = "",
    channel: str = "instagram",
    render_mode: str = "draft",
    angle_override: str | None = None,
    run_id: str | None = None,
    runs_dir: Path = RUNS_DIR,
) -> dict[str, str]:
    resolved_id = _validate_run_id_segment(run_id) if run_id else _next_run_id(runs_dir)
    run_dir = runs_dir / resolved_id
    if run_dir.exists():
        raise FileExistsError(f"Run directory already exists: {run_dir}")

    # Validate before creating folders so bad inputs leave no orphan directories.
    request = RunRequest(
        run_id=resolved_id,
        client=client,
        channel=channel,
        target_format=target_format,  # type: ignore[arg-type]
        render_mode=render_mode,  # type: ignore[arg-type]
        goal=goal,
        reference_urls=ref_urls or [],
        angle_override=angle_override,
    )
    state = RunState(run_id=resolved_id, client=client)

    run_dir.mkdir(parents=True, exist_ok=False)
    for stage_folder in DEFAULT_STAGES:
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
    runs_dir: Path = RUNS_DIR,
) -> dict[str, object]:
    resolved_id = _validate_run_id_segment(run_id)
    state_path = runs_dir / resolved_id / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"Run state not found: {state_path}")

    state = RunState.model_validate_json(state_path.read_text(encoding="utf-8"))
    entry = state.stages.get(stage, StageEntry())

    merged_artifacts = list(entry.artifacts)
    for item in artifacts or []:
        normalized = item.replace("\\", "/")
        if normalized not in merged_artifacts:
            merged_artifacts.append(normalized)

    updated_entry = StageEntry(
        status=status,  # type: ignore[arg-type]
        artifacts=merged_artifacts,
        updated_at=_utc_now(),
    )
    state.stages[stage] = updated_entry
    state.current_stage = stage

    validated = RunState.model_validate(state.model_dump())
    _atomic_write_text(state_path, validated.model_dump_json(indent=2) + "\n")

    return {
        "run_id": resolved_id,
        "stage": stage,
        "status": updated_entry.status,
        "artifacts": updated_entry.artifacts,
        "updated_at": updated_entry.updated_at,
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
    p_upd.add_argument("--stage", required=True, help="Stage name (e.g., 02-research)")
    p_upd.add_argument(
        "--status",
        required=True,
        choices=("pending", "done", "done_with_fallback", "blocked"),
        help="New stage status",
    )
    p_upd.add_argument(
        "--artifact",
        dest="artifacts",
        action="append",
        default=[],
        help="Artifact path produced by this stage (repeatable)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            result = init_run(
                client=args.client,
                target_format=args.target_format,
                ref_urls=args.ref_urls,
                goal=args.goal,
                channel=args.channel,
                render_mode=args.render_mode,
                angle_override=args.angle_override,
                run_id=args.run_id,
            )
        else:
            result = update_run(
                run_id=args.run_id,
                stage=args.stage,
                status=args.status,
                artifacts=args.artifacts,
            )
    except (ValueError, FileExistsError, FileNotFoundError, ValidationError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
