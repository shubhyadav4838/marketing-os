"""Local environment and repository preflight checks for Marketing OS."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VENV_SCRIPTS_DIR = REPO_ROOT / ".venv" / "Scripts"
VENV_WATCH_SCRIPTS_DIR = REPO_ROOT / ".venv_watch" / "Scripts"
HYPERFRAMES_LAUNCHER = (
    REPO_ROOT
    / ".agents"
    / "agents"
    / "video-editor"
    / "skills"
    / "hyperframes"
    / "scripts"
    / "plugin-cli.mjs"
)

REQUIRED_BINARIES = ("python", "node", "npm", "npx", "ffmpeg", "ffprobe", "yt-dlp")
API_KEYS = (
    ("GEMINI_API_KEY", True),
    ("GROQ_API_KEY", False),
    ("ELEVENLABS_API_KEY", False),
    ("APIFY_API_TOKEN", False),
)
ACTIVE_SUBAGENTS = (
    "brand-strategist",
    "ig-researcher",
    "video-reverse-engineer",
    "creative-director",
    "visual-assets",
    "threejs-animator",
    "audio-sfx",
    "video-editor",
)
PLAYBOOKS = (
    "brand_strategy_lessons.md",
    "ig_research_lessons.md",
    "video_reverse_engineer_lessons.md",
    "creative_direction_lessons.md",
    "visual_assets_lessons.md",
    "threejs_animator_lessons.md",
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
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        parsed[key.strip()] = bool(value.strip().strip('"').strip("'"))
    return parsed


def _parse_agent_skills(agent_md: Path) -> tuple[list[str], str | None]:
    """Extract the YAML frontmatter skills list from an agent.md file."""
    text = agent_md.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return [], "Missing opening YAML frontmatter delimiter '---'"

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return [], "Missing closing YAML frontmatter delimiter '---'"

    frontmatter = "\n".join(lines[1:end_idx])
    if importlib.util.find_spec("yaml"):
        import yaml

        data = yaml.safe_load(frontmatter) or {}
        if not isinstance(data, dict):
            return [], "Frontmatter did not parse to a YAML mapping"
        raw_skills = data.get("skills", [])
        if raw_skills is None:
            return [], None
        if not isinstance(raw_skills, list):
            return [], "'skills' frontmatter field must be a list"
        return [str(item).strip() for item in raw_skills], None

    skills: list[str] = []
    in_skills = False
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("skills:"):
            rest = stripped[len("skills:") :].strip()
            if rest == "[]":
                return [], None
            in_skills = True
            continue
        if in_skills:
            if line.startswith((" ", "\t", "-")):
                if stripped.startswith("-"):
                    skills.append(stripped[1:].strip().strip('"').strip("'"))
            else:
                break
    return skills, None


def _check_agents_root_file() -> tuple[bool, str]:
    for name in ("AGENTS.md", "AGENTS.MD"):
        if (REPO_ROOT / name).is_file():
            return True, name
    return False, "AGENTS.md"


def _check_hyperframes_cached() -> str | None:
    local_app = os.environ.get("LOCALAPPDATA")
    if not local_app:
        return None
    npx_dir = Path(local_app) / "npm-cache" / "_npx"
    if not npx_dir.is_dir():
        return None
    for pkg_json in npx_dir.glob("*/node_modules/hyperframes/package.json"):
        return str(pkg_json.parent)
    return None


def _check_gitignore(failures: list[str]) -> None:
    print("\n=== 7. Git Hygiene (.gitignore) ===")
    gitignore_path = REPO_ROOT / ".gitignore"
    if not gitignore_path.is_file():
        print("  [MISSING] .gitignore not found")
        failures.append("Missing .gitignore")
        return

    lines = [
        line.strip()
        for line in gitignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    env_rule = ".env" in lines or "/.env" in lines
    runs_rule = "runs/" in lines or "runs" in lines or "/runs/" in lines
    venv_watch_rule = ".venv_watch/" in lines or ".venv_watch" in lines or "/.venv_watch/" in lines

    git_bin = shutil.which("git")
    git_dir_exists = (REPO_ROOT / ".git").exists()

    for target, has_rule in ((".env", env_rule), ("runs/", runs_rule), (".venv_watch/", venv_watch_rule)):
        git_ignored: bool | None = None
        if git_bin and git_dir_exists:
            probe_target = target.rstrip("/")
            proc = subprocess.run(
                [git_bin, "check-ignore", "-q", probe_target],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                check=False,
            )
            git_ignored = proc.returncode == 0

        ok = has_rule and (git_ignored is None or git_ignored)
        if ok:
            suffix = " (verified via git check-ignore)" if git_ignored else " (in .gitignore)"
            print(f"  [OK]       {target} ignored{suffix}")
        else:
            print(f"  [MISSING]  {target} is not properly ignored by .gitignore")
            failures.append(f".gitignore missing ignore rule for {target}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing OS local preflight verification")
    parser.add_argument(
        "--strict-all-8",
        action="store_true",
        help="Require Phase 4 subagent (threejs-animator) to exist",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    failures: list[str] = []

    print("=== 1. System CLI Binaries on PATH ===")
    for name in REQUIRED_BINARIES:
        found = shutil.which(name)
        if found:
            print(f"  [OK]       {name} -> {found}")
        else:
            print(f"  [MISSING]  {name}")
            failures.append(f"Missing CLI binary: {name}")

    print("\n=== 2. Python Runtime & Dependencies ===")
    py_ok = sys.version_info >= (3, 10)
    print(
        f"  [{'OK' if py_ok else 'FAIL':8}] "
        f"Python {sys.version.split()[0]} (requires >= 3.10)"
    )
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
            print(f"  [{tag:8}] {dist_name} ({ver})")
            if not ok:
                failures.append(f"{dist_name} >= 2 required (found {ver})")
        else:
            print(f"  [MISSING]  {dist_name} (install via: pip install -r requirements.txt)")
            failures.append(f"Missing Python package: {dist_name}")

    print("\n=== 3. Environment & API Keys (.env) ===")
    env_path = REPO_ROOT / ".env"
    if env_path.is_file():
        print(f"  [OK]       .env found ({env_path.name})")
    else:
        print("  [MISSING]  .env not found (copy .env.example -> .env)")
        failures.append("Missing .env file")

    env_file_keys = _read_env_keys(env_path)
    for key, required in API_KEYS:
        is_set = env_file_keys.get(key, False) or bool(os.environ.get(key, "").strip())
        level = "REQUIRED" if required else "OPTIONAL"
        status = "SET" if is_set else "MISSING"
        print(f"  [{status:8}] {key} ({level})")
        if required and not is_set:
            failures.append(f"Missing required API key: {key}")

    print("\n=== 4. Core Agents & Spine Files ===")
    agents_ok, agents_name = _check_agents_root_file()
    print(f"  [{'OK' if agents_ok else 'MISSING':8}] {agents_name}")
    if not agents_ok:
        failures.append("Missing AGENTS.md")

    learn_skill = REPO_ROOT / ".agents" / "skills" / "agency-learn" / "SKILL.md"
    learn_ok = learn_skill.is_file()
    print(f"  [{'OK' if learn_ok else 'MISSING':8}] .agents/skills/agency-learn/SKILL.md")
    if not learn_ok:
        failures.append("Missing .agents/skills/agency-learn/SKILL.md")

    for agent in ACTIVE_SUBAGENTS:
        agent_dir = REPO_ROOT / ".agents" / "agents" / agent
        expected = agent_dir / "agent.md"
        if not expected.is_file():
            misplaced = agent_dir / "skills" / "agent.md"
            hint = f" (found misplaced at .agents/agents/{agent}/skills/agent.md)" if misplaced.is_file() else ""
            print(f"  [MISSING]  .agents/agents/{agent}/agent.md{hint}")
            failures.append(f"Missing .agents/agents/{agent}/agent.md")
            continue

        skills_list, parse_err = _parse_agent_skills(expected)
        if parse_err:
            print(f"  [FAIL]     .agents/agents/{agent}/agent.md ({parse_err})")
            failures.append(f"Invalid frontmatter in .agents/agents/{agent}/agent.md: {parse_err}")
            continue

        bad_refs: list[str] = []
        for skill_ref in skills_list:
            if "<" in skill_ref or ">" in skill_ref or not skill_ref:
                bad_refs.append(f"placeholder/empty '{skill_ref}'")
                continue
            skill_dir = agent_dir / skill_ref
            if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
                bad_refs.append(f"missing '{skill_ref}/SKILL.md'")

        if bad_refs:
            detail = "; ".join(bad_refs)
            print(f"  [FAIL]     .agents/agents/{agent}/agent.md ({detail})")
            failures.append(f"Broken skill references in {agent}/agent.md: {detail}")
        else:
            print(f"  [OK]       .agents/agents/{agent}/agent.md (skills: {len(skills_list)}/{len(skills_list)} verified)")

    print("\n=== 5. Skill Runtime CLIs (.venv, .venv_watch & PATH) ===")
    for cli_name, expected_path, required_by in (
        ("rea-video", VENV_SCRIPTS_DIR / "rea-video.exe", "video-reverse-engineer"),
        ("watch-skill", VENV_WATCH_SCRIPTS_DIR / "watch-skill.exe", "ig-researcher"),
    ):
        if expected_path.is_file():
            print(f"  [OK]       {cli_name} -> {expected_path} ({required_by})")
        else:
            print(f"  [MISSING]  {cli_name} expected at {expected_path} (required by {required_by})")
            failures.append(f"Missing skill CLI: {expected_path.relative_to(REPO_ROOT).as_posix()} (required by {required_by})")

    if HYPERFRAMES_LAUNCHER.is_file() and shutil.which("node") and shutil.which("npx"):
        cached = _check_hyperframes_cached()
        cache_note = f"; cached at {cached}" if cached else "; downloads via npx on first run"
        print(f"  [OK]       hyperframes launcher -> {HYPERFRAMES_LAUNCHER.relative_to(REPO_ROOT).as_posix()}{cache_note}")
    else:
        print("  [MISSING]  hyperframes launcher or node/npx runtime")
        failures.append("Missing hyperframes plugin-cli.mjs or node/npx")

    print("\n=== 6. Playbooks & Experiment Log ===")
    for pb in PLAYBOOKS:
        pb_path = REPO_ROOT / "playbooks" / pb
        ok = pb_path.is_file()
        print(f"  [{'OK' if ok else 'MISSING':8}] playbooks/{pb}")
        if not ok:
            failures.append(f"Missing playbooks/{pb}")

    log_path = REPO_ROOT / "playbooks" / "experiment_log.jsonl"
    log_ok = log_path.is_file()
    print(f"  [{'OK' if log_ok else 'MISSING':8}] playbooks/experiment_log.jsonl")
    if not log_ok:
        failures.append("Missing playbooks/experiment_log.jsonl")

    _check_gitignore(failures)

    print("\n=== Summary ===")
    if failures:
        print(f"PREFLIGHT FAILED ({len(failures)} required issue(s)):")
        for item in failures:
            print(f"  - {item}")
        return 1

    scope_label = "all 8 agents" if args.strict_all_8 else "Phase 4 spine"
    print(f"PREFLIGHT PASSED: environment and {scope_label} ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
