"""Local environment and repository preflight checks for Marketing OS."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_BINARIES = ("python", "node", "ffmpeg", "ffprobe", "yt-dlp")
API_KEYS = (
    ("GEMINI_API_KEY", True),
    ("GROQ_API_KEY", False),
    ("ELEVENLABS_API_KEY", False),
    ("APIFY_API_TOKEN", False),
)
SUBAGENTS = (
    "brand-strategist",
    "ig-researcher",
    "creative-director",
    "visual-assets",
    "audio-sfx",
    "video-editor",
)
PLAYBOOKS = (
    "brand_strategy_lessons.md",
    "ig_research_lessons.md",
    "creative_direction_lessons.md",
    "visual_assets_lessons.md",
    "audio_sfx_lessons.md",
    "video_editor_lessons.md",
)


def _read_env_keys(env_path: Path) -> dict[str, bool]:
    """Return key->is_non_empty without ever exposing values."""
    if not env_path.is_file():
        return {}
    if importlib.util.find_spec("dotenv"):
        from dotenv import dotenv_values

        raw = dotenv_values(env_path)
        return {k: bool((v or "").strip()) for k, v in raw.items() if k}

    parsed: dict[str, bool] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        parsed[key.strip()] = bool(value.strip().strip('"').strip("'"))
    return parsed


def _check_agents_root_file() -> tuple[bool, str]:
    for name in ("AGENTS.md", "AGENTS.MD"):
        if (REPO_ROOT / name).is_file():
            return True, name
    return False, "AGENTS.md"


def main() -> int:
    failures: list[str] = []

    print("=== 1. CLI Binaries on PATH ===")
    for name in REQUIRED_BINARIES:
        found = shutil.which(name)
        if found:
            print(f"  [OK]      {name} -> {found}")
        else:
            print(f"  [MISSING] {name}")
            failures.append(f"Missing CLI binary: {name}")

    print("\n=== 2. Python Runtime & Dependencies ===")
    py_ok = sys.version_info >= (3, 10)
    print(f"  [{'OK' if py_ok else 'FAIL'}]{' ' * (4 if py_ok else 2)} Python {sys.version.split()[0]} (requires >= 3.10)")
    if not py_ok:
        failures.append("Python >= 3.10 required")

    for import_name, dist_name in (("pydantic", "pydantic"), ("dotenv", "python-dotenv"), ("PIL", "Pillow")):
        if importlib.util.find_spec(import_name):
            try:
                ver = importlib.metadata.version(dist_name)
            except importlib.metadata.PackageNotFoundError:
                ver = "installed"
            ok = True
            if dist_name == "pydantic" and ver != "installed":
                major = int(ver.split(".", 1)[0])
                ok = major >= 2
            tag = "OK" if ok else "FAIL"
            print(f"  [{tag:7}] {dist_name} ({ver})")
            if not ok:
                failures.append(f"{dist_name} >= 2 required (found {ver})")
        else:
            print(f"  [MISSING] {dist_name} (install via: pip install -r requirements.txt)")
            failures.append(f"Missing Python package: {dist_name}")

    print("\n=== 3. Environment & API Keys (.env) ===")
    env_path = REPO_ROOT / ".env"
    if env_path.is_file():
        print(f"  [OK]      .env found ({env_path.name})")
    else:
        print("  [MISSING] .env not found (copy .env.example -> .env)")
        failures.append("Missing .env file")

    env_file_keys = _read_env_keys(env_path)
    for key, required in API_KEYS:
        is_set = env_file_keys.get(key, False) or bool(os.environ.get(key, "").strip())
        level = "REQUIRED" if required else "OPTIONAL"
        status = "SET" if is_set else "MISSING"
        print(f"  [{status:7}] {key} ({level})")
        if required and not is_set:
            failures.append(f"Missing required API key: {key}")

    print("\n=== 4. Repository Spine & Subagent Specs ===")
    agents_ok, agents_name = _check_agents_root_file()
    print(f"  [{'OK' if agents_ok else 'MISSING':7}] {agents_name}")
    if not agents_ok:
        failures.append("Missing AGENTS.md")

    learn_skill = REPO_ROOT / ".agents" / "skills" / "agency-learn" / "SKILL.md"
    learn_ok = learn_skill.is_file()
    print(f"  [{'OK' if learn_ok else 'MISSING':7}] .agents/skills/agency-learn/SKILL.md")
    if not learn_ok:
        failures.append("Missing .agents/skills/agency-learn/SKILL.md")

    for agent in SUBAGENTS:
        expected = REPO_ROOT / ".agents" / "agents" / agent / "agent.md"
        if expected.is_file():
            print(f"  [OK]      .agents/agents/{agent}/agent.md")
        else:
            misplaced = REPO_ROOT / ".agents" / "agents" / agent / "skills" / "agent.md"
            hint = f" (found misplaced at .agents/agents/{agent}/skills/agent.md)" if misplaced.is_file() else ""
            print(f"  [MISSING] .agents/agents/{agent}/agent.md{hint}")
            failures.append(f"Missing .agents/agents/{agent}/agent.md")

    for pb in PLAYBOOKS:
        pb_path = REPO_ROOT / "playbooks" / pb
        ok = pb_path.is_file()
        print(f"  [{'OK' if ok else 'MISSING':7}] playbooks/{pb}")
        if not ok:
            failures.append(f"Missing playbooks/{pb}")

    log_path = REPO_ROOT / "playbooks" / "experiment_log.jsonl"
    log_ok = log_path.is_file()
    print(f"  [{'OK' if log_ok else 'MISSING':7}] playbooks/experiment_log.jsonl")
    if not log_ok:
        failures.append("Missing playbooks/experiment_log.jsonl")

    print("\n=== Summary ===")
    if failures:
        print(f"PREFLIGHT FAILED ({len(failures)} required issue(s)):")
        for item in failures:
            print(f"  - {item}")
        return 1

    print("PREFLIGHT PASSED: environment and Phase 1 spine ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
