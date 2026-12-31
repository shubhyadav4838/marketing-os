"""Deterministic Stage 3 storyboard QA linter for Instagram Reels."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from slices.instagram.config import (
    BANNED_HOOK_OPENERS,
    CAPTION_ACCENT_MIN_CONTRAST_RATIO,
    LAUNCH_TEASER_FINAL_HOLD_MIN_SEC,
    MAX_BESPOKE_AI_HERO_SHOTS,
    MAX_WORDS_PER_SEC,
    OPEN_LOOP_QUESTION_MAX_HARD,
    OPEN_LOOP_QUESTION_WORD_RANGE,
    TRIGGER_WORD_MAX_WORDS,
    VALID_ASSET_TYPES,
    VALID_AUDIO_CUE_ROLES,
    VALID_AUDIO_MODES,
    VALID_LOOP_ROLES,
    VALID_NARRATIVE_MODES,
)

TIMESTAMP_TOL_SEC = 0.05
HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
TOKEN_RE = re.compile(r"[a-z0-9']+")
MASTER_LOOP_ID = "loop-master"
OPEN_MASTER_MAX_START_SEC = 3.5
VALID_LOOP_TRACK_END_STATES = frozenset({"sealed", "open_hook"})
LOOP_TRACK_NODE_RANGE = (3, 6)


def _normalize_tokens(text: str) -> list[str]:
    normalized = text.replace("\u2019", "'").replace("\u2018", "'").lower()
    return [tok.strip("'") for tok in TOKEN_RE.findall(normalized) if tok.strip("'")]


def _contains_token_sequence(haystack: list[str], needle: list[str]) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    span = len(needle)
    return any(haystack[i : i + span] == needle for i in range(len(haystack) - span + 1))


def _parse_hex_rgb(raw_hex: str) -> tuple[int, int, int]:
    match = HEX_COLOR_RE.match(raw_hex.strip())
    if not match:
        raise ValueError(f"Invalid hex color: {raw_hex!r}")
    value = match.group(1)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def _channel(val: int) -> float:
        c = val / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def compute_contrast_ratio(hex_a: str, hex_b: str) -> float:
    """Compute exact WCAG 2.1 contrast ratio between two #RRGGBB colors."""
    lum_a = _relative_luminance(_parse_hex_rgb(hex_a))
    lum_b = _relative_luminance(_parse_hex_rgb(hex_b))
    lighter, darker = max(lum_a, lum_b), min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def suggest_accessible_accent(
    accent_hex: str,
    bg_hex: str,
    min_ratio: float = CAPTION_ACCENT_MIN_CONTRAST_RATIO,
) -> str:
    """Blend accent toward white (dark bg) or black (light bg) until contrast passes."""
    ar, ag, ab = _parse_hex_rgb(accent_hex)
    bg_lum = _relative_luminance(_parse_hex_rgb(bg_hex))
    if compute_contrast_ratio(accent_hex, bg_hex) >= min_ratio:
        return f"#{ar:02X}{ag:02X}{ab:02X}"

    target = 255.0 if bg_lum < 0.5 else 0.0
    lo, hi = 0.0, 1.0
    best = (int(target), int(target), int(target))
    for _ in range(24):
        mid = (lo + hi) / 2.0
        cand = (
            round(ar + (target - ar) * mid),
            round(ag + (target - ag) * mid),
            round(ab + (target - ab) * mid),
        )
        cand_hex = f"#{cand[0]:02X}{cand[1]:02X}{cand[2]:02X}"
        if compute_contrast_ratio(cand_hex, bg_hex) >= min_ratio:
            best = cand
            hi = mid
        else:
            lo = mid
    return f"#{best[0]:02X}{best[1]:02X}{best[2]:02X}"


def _ascii_cell(value: Any) -> str:
    if value is None:
        return "-"
    text = str(value).strip()
    if not text:
        return "-"
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    text = re.sub(r"\s+", " ", text).replace("|", "\\|")
    return text.encode("ascii", errors="replace").decode("ascii")


def format_approval_table(storyboard: dict[str, Any]) -> str:
    """Render the Stage 3 Loop Chain Map Markdown approval table (ASCII-safe)."""
    lines = [
        "## Loop Chain Map (Stage 3 Approval Gate)",
        "",
        "| Shot | Time | Beat & Role | Spoken Line | Opens Question | Trigger Word | Visual Withhold |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for shot in storyboard.get("shots", []):
        if not isinstance(shot, dict):
            continue
        shot_id = _ascii_cell(shot.get("shot_id"))
        start = shot.get("start_sec")
        end = shot.get("end_sec")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            time_range = f"{start:.1f}-{end:.1f}s"
        else:
            time_range = "-"
        beat = shot.get("beat")
        role = shot.get("loop_role")
        beat_role = f"{beat} / {role}" if beat and role else (beat or role or "-")
        lines.append(
            f"| {shot_id} | {time_range} | {_ascii_cell(beat_role)} | "
            f"{_ascii_cell(shot.get('spoken_script'))} | "
            f"{_ascii_cell(shot.get('opens_question'))} | "
            f"{_ascii_cell(shot.get('trigger_word'))} | "
            f"{_ascii_cell(shot.get('visual_withhold'))} |"
        )
    return "\n".join(lines)


def _add_error(errors: list[dict[str, Any]], code: str, message: str, shot_id: str | None = None) -> None:
    errors.append({"code": code, "shot_id": shot_id, "message": message})


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_weak_hook(shot: dict[str, Any], errors: list[dict[str, Any]]) -> None:
    spoken = str(shot.get("spoken_script") or "")
    normalized_spoken = " ".join(_normalize_tokens(spoken))
    for opener in BANNED_HOOK_OPENERS:
        opener_norm = " ".join(_normalize_tokens(opener))
        if opener_norm and (
            normalized_spoken == opener_norm or normalized_spoken.startswith(opener_norm + " ")
        ):
            _add_error(
                errors,
                "WEAK_HOOK_OPENER",
                f"Beat 1 opens with banned weak phrase '{opener}'",
                shot.get("shot_id"),
            )
            break


def _check_trigger_word(
    shot: dict[str, Any],
    errors: list[dict[str, Any]],
    *,
    required: bool,
) -> None:
    shot_id = shot.get("shot_id")
    raw_trigger = shot.get("trigger_word")
    if not _is_non_empty_str(raw_trigger):
        if required:
            _add_error(
                errors,
                "INVALID_TRIGGER_WORD",
                "trigger_word must be a non-empty string on open_master/bridge_reopen beats",
                shot_id,
            )
        return

    trigger_tokens = _normalize_tokens(raw_trigger)
    if not (1 <= len(trigger_tokens) <= TRIGGER_WORD_MAX_WORDS):
        _add_error(
            errors,
            "INVALID_TRIGGER_WORD",
            f"trigger_word must have 1-{TRIGGER_WORD_MAX_WORDS} words (got {len(trigger_tokens)})",
            shot_id,
        )
        return

    spoken_tokens = _normalize_tokens(str(shot.get("spoken_script") or ""))
    if not _contains_token_sequence(spoken_tokens, trigger_tokens):
        _add_error(
            errors,
            "TRIGGER_WORD_NOT_IN_SCRIPT",
            f"trigger_word '{raw_trigger}' does not appear verbatim in spoken_script",
            shot_id,
        )


def _validate_open_loops(
    storyboard: dict[str, Any],
    shots: list[dict[str, Any]],
    total_duration_sec: float,
    errors: list[dict[str, Any]],
    warnings: list[str],
) -> None:
    master_loop = storyboard.get("master_loop")
    master_closed_in_shot: str | None = None
    master_opened_in_shot: str | None = None
    if not isinstance(master_loop, dict):
        _add_error(errors, "MISSING_MASTER_LOOP", "master_loop object is required in chained_open_loop mode")
    else:
        required_fields = ("loop_id", "question", "opened_in_shot", "closed_in_shot", "payoff_summary")
        missing = [f for f in required_fields if not _is_non_empty_str(master_loop.get(f))]
        if master_loop.get("loop_id") != MASTER_LOOP_ID or missing:
            _add_error(
                errors,
                "INVALID_MASTER_LOOP",
                f"master_loop must have loop_id='{MASTER_LOOP_ID}' and non-empty fields {required_fields}",
            )
        master_opened_in_shot = master_loop.get("opened_in_shot")
        master_closed_in_shot = master_loop.get("closed_in_shot")

    first = shots[0]
    first_id = first.get("shot_id")
    first_start = first.get("start_sec")
    if (
        not _is_num(first_start)
        or float(first_start) >= OPEN_MASTER_MAX_START_SEC
        or first.get("loop_role") != "open_master"
        or first.get("loop_id") != MASTER_LOOP_ID
        or (master_opened_in_shot is not None and master_opened_in_shot != first_id)
    ):
        _add_error(
            errors,
            "INVALID_MASTER_OPEN",
            (
                f"Beat 1 must start < {OPEN_MASTER_MAX_START_SEC}s with loop_role='open_master', "
                f"loop_id='{MASTER_LOOP_ID}', and match master_loop.opened_in_shot"
            ),
            first_id,
        )

    _check_weak_hook(first, errors)

    opened_loops: dict[str, int] = {}
    open_micro_loops: set[str] = set()
    last_opened_micro: str | None = None
    master_closed = False
    close_master_idx: int | None = None
    q_min, q_max = OPEN_LOOP_QUESTION_WORD_RANGE

    for idx, shot in enumerate(shots):
        shot_id = shot.get("shot_id")
        role = shot.get("loop_role")
        loop_id = shot.get("loop_id")
        closes_id = shot.get("closes_loop_id")

        if role not in VALID_LOOP_ROLES:
            _add_error(
                errors,
                "INVALID_LOOP_ROLE",
                f"Invalid loop_role '{role}'; expected one of {sorted(VALID_LOOP_ROLES)}",
                shot_id,
            )
            continue

        if role == "open_master":
            if idx != 0:
                _add_error(errors, "DUPLICATE_MASTER_OPEN", "open_master is only allowed on Beat 1", shot_id)
            else:
                opened_loops[MASTER_LOOP_ID] = idx

        elif role == "bridge_reopen":
            if master_closed:
                _add_error(errors, "REOPEN_AFTER_CLOSE", "bridge_reopen cannot appear after close_master", shot_id)
            if not _is_non_empty_str(loop_id) or loop_id == MASTER_LOOP_ID or loop_id in opened_loops:
                _add_error(
                    errors,
                    "INVALID_LOOP_ID",
                    f"bridge_reopen requires a unique non-empty loop_id != '{MASTER_LOOP_ID}'",
                    shot_id,
                )
            else:
                if _is_non_empty_str(closes_id):
                    if closes_id == MASTER_LOOP_ID or closes_id not in opened_loops:
                        _add_error(
                            errors,
                            "INVALID_CLOSES_LOOP_ID",
                            f"closes_loop_id '{closes_id}' must reference an earlier open micro-loop",
                            shot_id,
                        )
                    else:
                        open_micro_loops.discard(closes_id)
                opened_loops[loop_id] = idx
                open_micro_loops.add(loop_id)
                last_opened_micro = loop_id

        elif role == "close_master":
            if master_closed:
                _add_error(errors, "DUPLICATE_MASTER_CLOSE", "close_master may only appear once", shot_id)
            else:
                if closes_id != MASTER_LOOP_ID:
                    _add_error(
                        errors,
                        "INVALID_MASTER_CLOSE",
                        f"close_master must set closes_loop_id='{MASTER_LOOP_ID}'",
                        shot_id,
                    )
                master_closed = True
                close_master_idx = idx
                if last_opened_micro and last_opened_micro in open_micro_loops:
                    open_micro_loops.discard(last_opened_micro)
                shot_start = float(shot.get("start_sec", 0.0)) if _is_num(shot.get("start_sec")) else 0.0
                if total_duration_sec > 0 and shot_start < total_duration_sec * 0.65 and idx < len(shots) - 3:
                    warnings.append(
                        f"Early climax: close_master at {shot_id} ({shot_start:.1f}s) precedes final 35% of runtime"
                    )

        elif role == "direct_offer":
            if not master_closed:
                warnings.append(f"direct_offer beat '{shot_id}' appears before close_master")

        if role in ("open_master", "bridge_reopen"):
            question = shot.get("opens_question")
            q_words = len(_normalize_tokens(question)) if _is_non_empty_str(question) else 0
            if not _is_non_empty_str(question) or q_words < q_min or q_words > OPEN_LOOP_QUESTION_MAX_HARD:
                _add_error(
                    errors,
                    "INVALID_OPENS_QUESTION",
                    f"opens_question must be {q_min}-{OPEN_LOOP_QUESTION_MAX_HARD} words (target {q_min}-{q_max})",
                    shot_id,
                )
            elif q_words > q_max:
                warnings.append(f"{shot_id}: opens_question has {q_words} words (target {q_min}-{q_max})")

            if not _is_non_empty_str(shot.get("visual_withhold")):
                _add_error(
                    errors,
                    "MISSING_VISUAL_WITHHOLD",
                    "visual_withhold is required on open_master and bridge_reopen beats",
                    shot_id,
                )
            _check_trigger_word(shot, errors, required=True)
        else:
            _check_trigger_word(shot, errors, required=False)

    if not master_closed or close_master_idx is None:
        _add_error(errors, "UNCLOSED_MASTER_LOOP", f"'{MASTER_LOOP_ID}' is never closed by a close_master shot")
    elif master_closed_in_shot is not None and master_closed_in_shot != shots[close_master_idx].get("shot_id"):
        _add_error(
            errors,
            "UNCLOSED_MASTER_LOOP",
            (
                f"master_loop.closed_in_shot '{master_closed_in_shot}' does not match "
                f"close_master shot '{shots[close_master_idx].get('shot_id')}'"
            ),
            shots[close_master_idx].get("shot_id"),
        )

    if open_micro_loops:
        orphans = ", ".join(sorted(open_micro_loops))
        _add_error(errors, "ORPHAN_MICRO_LOOP", f"Unclosed micro-loop(s) remain open: {orphans}")

    track = storyboard.get("loop_progress_track")
    if isinstance(track, dict) and track.get("enabled") is True:
        shot_ids = {s.get("shot_id") for s in shots if _is_non_empty_str(s.get("shot_id"))}
        end_state = track.get("end_state")
        nodes = track.get("nodes")
        n_min, n_max = LOOP_TRACK_NODE_RANGE
        if end_state not in VALID_LOOP_TRACK_END_STATES:
            _add_error(
                errors,
                "INVALID_LOOP_TRACK",
                f"loop_progress_track.end_state must be one of {sorted(VALID_LOOP_TRACK_END_STATES)}",
            )
        elif not isinstance(nodes, list) or not (n_min <= len(nodes) <= n_max):
            _add_error(
                errors,
                "INVALID_LOOP_TRACK",
                f"loop_progress_track.nodes must contain {n_min}-{n_max} entries",
            )
        else:
            for node in nodes:
                if (
                    not isinstance(node, dict)
                    or node.get("shot_id") not in shot_ids
                    or not _is_non_empty_str(node.get("label"))
                    or not _is_non_empty_str(node.get("icon"))
                ):
                    _add_error(
                        errors,
                        "INVALID_LOOP_TRACK",
                        "Each loop_progress_track node requires valid shot_id, label, and icon",
                    )
                    break


def _check_brand_contrast(
    brand_dna_path: Path,
    errors: list[dict[str, Any]],
) -> tuple[float | None, bool | None, str | None]:
    if not brand_dna_path.is_file():
        _add_error(errors, "INVALID_BRAND_DNA", f"brand_dna.json not found: {brand_dna_path}")
        return None, None, None
    try:
        brand_dna = json.loads(brand_dna_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        _add_error(errors, "INVALID_BRAND_DNA", f"Invalid brand_dna JSON: {exc}")
        return None, None, None

    palette = (brand_dna.get("visual_seeds") or {}).get("palette") or {}
    accent = palette.get("accent")
    background = palette.get("background")
    if not _is_non_empty_str(accent) or not _is_non_empty_str(background):
        _add_error(errors, "INVALID_BRAND_DNA", "brand_dna missing visual_seeds.palette.accent or background")
        return None, None, None

    try:
        ratio = compute_contrast_ratio(accent, background)
    except ValueError as exc:
        _add_error(errors, "INVALID_BRAND_DNA", str(exc))
        return None, None, None

    rounded_ratio = round(ratio, 2)
    passed = ratio >= CAPTION_ACCENT_MIN_CONTRAST_RATIO
    suggested: str | None = None
    if not passed:
        suggested = suggest_accessible_accent(accent, background, CAPTION_ACCENT_MIN_CONTRAST_RATIO)
        _add_error(
            errors,
            "LOW_ACCENT_CONTRAST",
            (
                f"Accent {accent} on background {background} has contrast {rounded_ratio}:1 "
                f"(< {CAPTION_ACCENT_MIN_CONTRAST_RATIO}:1); suggested caption-safe accent: {suggested}"
            ),
        )
    return rounded_ratio, passed, suggested


def _validate_audio_cues(storyboard: dict[str, Any], errors: list[dict[str, Any]]) -> None:
    audio_mode = storyboard.get("audio_mode")
    if audio_mode is not None and (not isinstance(audio_mode, str) or audio_mode not in VALID_AUDIO_MODES):
        _add_error(
            errors,
            "INVALID_AUDIO_MODE",
            f"Invalid audio_mode '{audio_mode}'; expected one of {sorted(VALID_AUDIO_MODES)}",
        )

    raw_cues = storyboard.get("audio_cues")
    if raw_cues is None:
        return
    if not isinstance(raw_cues, list):
        _add_error(errors, "INVALID_AUDIO_CUE", "audio_cues must be a list of cue objects")
        return

    seen_ids: set[str] = set()
    for idx, cue in enumerate(raw_cues):
        if not isinstance(cue, dict):
            _add_error(errors, "INVALID_AUDIO_CUE", f"audio_cues[{idx}] must be an object")
            continue
        cue_id = cue.get("cue_id")
        if not _is_non_empty_str(cue_id):
            _add_error(errors, "INVALID_AUDIO_CUE", f"audio_cues[{idx}] missing non-empty cue_id")
            continue
        if cue_id in seen_ids:
            _add_error(errors, "INVALID_AUDIO_CUE", f"Duplicate audio_cues cue_id '{cue_id}'")
        seen_ids.add(cue_id)

        role = cue.get("role")
        if role not in VALID_AUDIO_CUE_ROLES:
            _add_error(
                errors,
                "INVALID_AUDIO_CUE",
                f"audio_cues '{cue_id}' has invalid role '{role}'; expected one of {sorted(VALID_AUDIO_CUE_ROLES)}",
            )
        start_sec = cue.get("start_sec")
        if not _is_num(start_sec) or float(start_sec) < 0.0:
            _add_error(errors, "INVALID_AUDIO_CUE", f"audio_cues '{cue_id}' start_sec must be >= 0")
        duration_sec = cue.get("duration_sec")
        if not _is_num(duration_sec) or float(duration_sec) <= 0.0:
            _add_error(errors, "INVALID_AUDIO_CUE", f"audio_cues '{cue_id}' duration_sec must be > 0")
        stem_dur = cue.get("stem_duration_sec")
        if stem_dur is not None and (not _is_num(stem_dur) or not (0.5 <= float(stem_dur) <= 30.0)):
            _add_error(
                errors,
                "INVALID_AUDIO_CUE",
                f"audio_cues '{cue_id}' stem_duration_sec must be between 0.5 and 30.0",
            )
        influence = cue.get("prompt_influence")
        if influence is not None and (not _is_num(influence) or not (0.0 <= float(influence) <= 1.0)):
            _add_error(
                errors,
                "INVALID_AUDIO_CUE",
                f"audio_cues '{cue_id}' prompt_influence must be between 0.0 and 1.0",
            )


def _validate_teaser_final_hold(
    storyboard: dict[str, Any],
    shots: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    warnings: list[str],
    *,
    require_teaser_hold: bool,
) -> None:
    cta_shots = [s for s in shots if s.get("beat") == "cta"]
    target_shot = cta_shots[-1] if cta_shots else shots[-1]
    dur = target_shot.get("duration_sec")
    if not _is_num(dur):
        return
    dur_f = float(dur)
    if dur_f >= LAUNCH_TEASER_FINAL_HOLD_MIN_SEC:
        return
    shot_id = target_shot.get("shot_id")
    if storyboard.get("audio_mode") == "score_only_kinetic" or require_teaser_hold:
        _add_error(
            errors,
            "FINAL_LOCKUP_HOLD_TOO_SHORT",
            (
                f"Final lockup shot '{shot_id}' holds only {dur_f:.2f}s "
                f"(< {LAUNCH_TEASER_FINAL_HOLD_MIN_SEC:.1f}s minimum for launch teasers)"
            ),
            shot_id,
        )
    elif storyboard.get("narrative_mode") == "direct_offer" and target_shot.get("beat") == "cta":
        warnings.append(
            f"Final CTA shot '{shot_id}' holds {dur_f:.2f}s "
            f"(recommended >= {LAUNCH_TEASER_FINAL_HOLD_MIN_SEC:.1f}s for readability)"
        )


def validate_storyboard(
    storyboard_path: Path,
    *,
    brand_dna_path: Path | None = None,
    require_open_loops: bool = False,
    require_teaser_hold: bool = False,
) -> dict[str, Any]:
    """Validate a Stage 3 storyboard.json and return a structured QA report."""
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    report: dict[str, Any] = {
        "file": storyboard_path.as_posix(),
        "passed": False,
        "narrative_mode": None,
        "mode_evaluated": None,
        "accent_contrast_ratio": None,
        "wcag_aa_passed": None,
        "suggested_caption_accent": None,
        "metrics": {},
        "warnings": warnings,
        "errors": errors,
    }

    if not storyboard_path.is_file():
        _add_error(errors, "FILE_NOT_FOUND", f"Storyboard not found: {storyboard_path}")
        return report

    try:
        storyboard = json.loads(storyboard_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        _add_error(errors, "INVALID_JSON", f"Invalid storyboard JSON: {exc}")
        return report

    if not isinstance(storyboard, dict):
        _add_error(errors, "INVALID_SCHEMA", "Storyboard root must be a JSON object")
        return report

    shots = storyboard.get("shots")
    if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
        _add_error(errors, "INVALID_SCHEMA", "Storyboard must contain a non-empty 'shots' list of objects")
        return report

    # Structural checks (always enforced, including legacy storyboards)
    total_duration = 0.0
    total_words = 0
    seen_assets: set[str] = set()
    ai_hero_count = 0
    prev_end: float | None = None

    for idx, shot in enumerate(shots):
        shot_id = shot.get("shot_id") or f"shot-index-{idx}"
        start = shot.get("start_sec")
        end = shot.get("end_sec")
        dur = shot.get("duration_sec")

        if not (_is_num(start) and _is_num(end) and _is_num(dur)):
            _add_error(errors, "NON_CONTIGUOUS_TIMESTAMPS", "start_sec, end_sec, and duration_sec must be numbers", shot_id)
        else:
            start_f, end_f, dur_f = float(start), float(end), float(dur)
            total_duration += dur_f
            if idx == 0 and abs(start_f) > TIMESTAMP_TOL_SEC:
                _add_error(errors, "NON_CONTIGUOUS_TIMESTAMPS", f"First shot must start at 0.0s (got {start_f})", shot_id)
            if abs((end_f - start_f) - dur_f) > TIMESTAMP_TOL_SEC or dur_f <= 0:
                _add_error(
                    errors,
                    "NON_CONTIGUOUS_TIMESTAMPS",
                    f"duration_sec ({dur_f}) does not match end_sec - start_sec ({end_f - start_f:.2f})",
                    shot_id,
                )
            if prev_end is not None and abs(start_f - prev_end) > TIMESTAMP_TOL_SEC:
                _add_error(
                    errors,
                    "NON_CONTIGUOUS_TIMESTAMPS",
                    f"start_sec ({start_f}) does not match previous end_sec ({prev_end})",
                    shot_id,
                )
            prev_end = end_f

        spoken = shot.get("spoken_script")
        if isinstance(spoken, str) and spoken.strip():
            total_words += len(spoken.split())

        asset_id = shot.get("asset_id")
        if not _is_non_empty_str(asset_id):
            _add_error(errors, "MISSING_ASSET_ID", "Shot is missing non-empty asset_id", shot_id)
        elif asset_id in seen_assets:
            _add_error(errors, "DUPLICATE_ASSET_ID", f"Duplicate asset_id '{asset_id}'", shot_id)
        else:
            seen_assets.add(asset_id)

        asset_type = shot.get("asset_type")
        if asset_type not in VALID_ASSET_TYPES:
            _add_error(
                errors,
                "INVALID_ASSET_TYPE",
                f"Invalid asset_type '{asset_type}'",
                shot_id,
            )
        elif asset_type == "bespoke_ai_hero":
            ai_hero_count += 1

    target_dur = storyboard.get("target_duration_sec")
    if _is_num(target_dur) and abs(total_duration - float(target_dur)) > TIMESTAMP_TOL_SEC:
        _add_error(
            errors,
            "DURATION_MISMATCH",
            f"sum(duration_sec)={total_duration:.2f}s != target_duration_sec={float(target_dur):.2f}s",
        )

    computed_wps = round(total_words / total_duration, 2) if total_duration > 0 else 0.0
    declared_wps = storyboard.get("words_per_sec")
    if computed_wps > MAX_WORDS_PER_SEC:
        _add_error(
            errors,
            "PACING_TOO_FAST",
            f"Computed pacing {computed_wps} words/sec exceeds max {MAX_WORDS_PER_SEC}",
        )
    elif _is_num(declared_wps) and float(declared_wps) > MAX_WORDS_PER_SEC:
        _add_error(
            errors,
            "PACING_TOO_FAST",
            f"Declared words_per_sec {declared_wps} exceeds max {MAX_WORDS_PER_SEC}",
        )

    if ai_hero_count > MAX_BESPOKE_AI_HERO_SHOTS:
        _add_error(
            errors,
            "AI_HERO_QUOTA_EXCEEDED",
            f"bespoke_ai_hero count {ai_hero_count} exceeds max {MAX_BESPOKE_AI_HERO_SHOTS}",
        )

    report["metrics"] = {
        "shot_count": len(shots),
        "total_duration_sec": round(total_duration, 2),
        "target_duration_sec": round(float(target_dur), 2) if _is_num(target_dur) else None,
        "total_spoken_words": total_words,
        "words_per_sec": computed_wps,
        "bespoke_ai_hero_count": ai_hero_count,
    }

    # Narrative mode & open-loop graph checks
    narrative_mode = storyboard.get("narrative_mode")
    report["narrative_mode"] = narrative_mode
    if narrative_mode is None:
        if require_open_loops:
            report["mode_evaluated"] = "chained_open_loop"
            _add_error(
                errors,
                "MISSING_NARRATIVE_MODE",
                "narrative_mode is required when --require-open-loops is set",
            )
            _validate_open_loops(storyboard, shots, total_duration, errors, warnings)
        else:
            report["mode_evaluated"] = "legacy"
            warnings.append("legacy_mode: narrative_mode omitted; open-loop graph checks skipped")
    elif narrative_mode not in VALID_NARRATIVE_MODES:
        report["mode_evaluated"] = "invalid"
        _add_error(
            errors,
            "INVALID_NARRATIVE_MODE",
            f"Invalid narrative_mode '{narrative_mode}'; expected one of {sorted(VALID_NARRATIVE_MODES)}",
        )
    elif narrative_mode == "direct_offer":
        report["mode_evaluated"] = "direct_offer"
        if require_open_loops:
            _add_error(
                errors,
                "OPEN_LOOPS_REQUIRED",
                "narrative_mode='direct_offer' rejected under --require-open-loops",
            )
        else:
            for shot in shots:
                role = shot.get("loop_role")
                if role is not None and role not in VALID_LOOP_ROLES:
                    _add_error(
                        errors,
                        "INVALID_LOOP_ROLE",
                        f"Invalid loop_role '{role}'",
                        shot.get("shot_id"),
                    )
            _check_weak_hook(shots[0], errors)
    else:
        report["mode_evaluated"] = "chained_open_loop"
        _validate_open_loops(storyboard, shots, total_duration, errors, warnings)

    _validate_audio_cues(storyboard, errors)
    _validate_teaser_final_hold(
        storyboard,
        shots,
        errors,
        warnings,
        require_teaser_hold=require_teaser_hold,
    )

    if brand_dna_path is not None:
        ratio, wcag_ok, suggested = _check_brand_contrast(brand_dna_path, errors)
        report["accent_contrast_ratio"] = ratio
        report["wcag_aa_passed"] = wcag_ok
        report["suggested_caption_accent"] = suggested

    report["passed"] = len(errors) == 0
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic Stage 3 Instagram storyboard QA linter")
    parser.add_argument("storyboard_path", type=Path, help="Path to 03-direction/storyboard.json")
    parser.add_argument("--brand-dna", type=Path, default=None, help="Optional path to brand_dna.json for WCAG check")
    parser.add_argument(
        "--require-open-loops",
        action="store_true",
        help="Fail legacy or direct_offer storyboards lacking chained open loops",
    )
    parser.add_argument(
        "--require-teaser-hold",
        action="store_true",
        help="Require final lockup/CTA shot duration >= 3.5s for launch teaser readability",
    )
    parser.add_argument(
        "--print-approval-table",
        action="store_true",
        help="Print the Stage 3 Markdown Loop Chain Map table",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = validate_storyboard(
        args.storyboard_path,
        brand_dna_path=args.brand_dna,
        require_open_loops=args.require_open_loops,
        require_teaser_hold=args.require_teaser_hold,
    )
    print(json.dumps(report, indent=2, ensure_ascii=True))
    if args.print_approval_table and args.storyboard_path.is_file():
        try:
            storyboard = json.loads(args.storyboard_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            storyboard = None
        if isinstance(storyboard, dict) and isinstance(storyboard.get("shots"), list):
            print()
            print(format_approval_table(storyboard))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
