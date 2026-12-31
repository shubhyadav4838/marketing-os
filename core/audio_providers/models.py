"""Provider-agnostic Pydantic v2 audio cue, result, and manifest contracts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.schemas import StageManifestBase

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

AudioRole = Literal["bed", "riser", "impact", "hit", "transition", "ambience"]
AudioMode = Literal["narrated", "score_only_kinetic"]

VALID_AUDIO_ROLES: frozenset[str] = frozenset(
    {"bed", "riser", "impact", "hit", "transition", "ambience"}
)
VALID_AUDIO_MODES: frozenset[str] = frozenset({"narrated", "score_only_kinetic"})
ONSET_TRIM_ROLES: frozenset[str] = frozenset({"hit", "impact", "transition"})

_SKIP_SFX_VALUES = frozenset({"", "none", "n/a", "na", "null", "silent"})


class AudioCue(BaseModel):
    """Declarative, vendor-agnostic sound cue emitted by creative-director."""

    model_config = ConfigDict(extra="allow")

    cue_id: str = Field(min_length=1)
    role: AudioRole
    start_sec: float = Field(ge=0.0)
    duration_sec: float = Field(gt=0.0)
    stem_duration_sec: float | None = Field(default=None, ge=0.5, le=30.0)
    loop: bool = False
    gain_db: float = -6.0
    prompt: str = ""
    tags: list[str] = Field(default_factory=list)
    preferred_provider: str = "auto"
    prompt_influence: float = Field(default=0.45, ge=0.0, le=1.0)
    fade_in_sec: float = Field(default=0.015, ge=0.0)
    fade_out_sec: float = Field(default=0.25, ge=0.0)
    shot_id: str | None = None
    trim_leading_silence: bool | None = None

    @field_validator("cue_id")
    @classmethod
    def _strip_cue_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("cue_id cannot be blank")
        return cleaned

    @field_validator("preferred_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, value: Any) -> str:
        if value is None:
            return "auto"
        cleaned = str(value).strip().lower()
        return cleaned or "auto"

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, value: Any) -> list[str]:
        if value is None:
            return []
        return [str(tag).strip().lower() for tag in value if str(tag).strip()]


class AudioStemResult(BaseModel):
    """Resolved stem output produced by any AudioProvider implementation."""

    model_config = ConfigDict(extra="allow")

    cue_id: str
    role: AudioRole
    provider: str
    file_path: str
    sample_rate_hz: int | None = None
    duration_sec: float | None = None
    cache_hit: bool = False
    cache_key: str | None = None
    estimated_credits: int = 0
    actual_credits: int | None = None
    fallback_reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderContext(BaseModel):
    """Mutable per-run execution context shared across provider resolution."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    out_dir: Path
    cache_dir: Path
    client: str | None = None
    repo_root: Path = REPO_ROOT
    offline: bool = False
    dry_run: bool = False
    credit_budget_ceiling: int = 1500
    credits_spent: int = 0
    providers_used: list[str] = Field(default_factory=list)
    fallbacks_triggered: list[str] = Field(default_factory=list)
    cache_hits: int = 0
    cache_misses: int = 0
    estimated_credits: int = 0
    actual_credits: int = 0
    retry_delay_sec: float = 1.0


class BeatMarker(BaseModel):
    """Single audio hit/cue marker exported in 04-audio/beat_map.json."""

    model_config = ConfigDict(extra="allow")

    time_sec: float = Field(ge=0.0)
    cue_id: str
    role: str
    shot_id: str | None = None
    label: str = ""


class BeatMap(BaseModel):
    """Contract for 04-audio/beat_map.json consumed by video-editor."""

    model_config = ConfigDict(extra="allow")

    run_id: str
    audio_mode: str
    total_duration_sec: float = Field(ge=0.0)
    bpm: float | None = None
    markers: list[BeatMarker] = Field(default_factory=list)


class AudioManifest(StageManifestBase):
    """Enriched Stage 4 audio_manifest.json contract."""

    audio_mode: str = "narrated"
    providers_used: list[str] = Field(default_factory=list)
    cache_hits: int = 0
    cache_misses: int = 0
    estimated_credits: int = 0
    actual_credits: int = 0
    credit_budget_ceiling: int = 1500
    measured_specs: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    cues: list[dict[str, Any]] = Field(default_factory=list)


def _infer_role_from_text(text: str) -> AudioRole:
    low = text.lower()
    if any(tok in low for tok in ("riser", "build", "swell", "crescendo")):
        return "riser"
    if any(tok in low for tok in ("impact", "drop", "boom", "sub-bass", "braam", "slam")):
        return "impact"
    if any(tok in low for tok in ("whoosh", "transition", "sweep", "whip", "swoosh")):
        return "transition"
    if any(tok in low for tok in ("ambience", "ambient", "room tone", "wind", "rain")):
        return "ambience"
    return "hit"


def _extract_tags(text: str, *, limit: int = 6) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    seen: list[str] = []
    for tok in tokens:
        if len(tok) < 3 or tok in ("the", "and", "with", "for", "from", "into", "over"):
            continue
        if tok not in seen:
            seen.append(tok)
        if len(seen) >= limit:
            break
    return seen


def cues_from_storyboard(storyboard: dict[str, Any]) -> tuple[str, list[AudioCue], float]:
    """Extract (audio_mode, cues, total_duration_sec) with legacy storyboard support."""
    shots = [s for s in (storyboard.get("shots") or []) if isinstance(s, dict)]

    raw_target = storyboard.get("target_duration_sec")
    if isinstance(raw_target, (int, float)) and not isinstance(raw_target, bool) and raw_target > 0:
        total_duration_sec = float(raw_target)
    else:
        total_duration_sec = sum(
            float(s.get("duration_sec", 0.0))
            for s in shots
            if isinstance(s.get("duration_sec"), (int, float)) and not isinstance(s.get("duration_sec"), bool)
        )
    total_duration_sec = round(max(0.0, total_duration_sec), 3)

    explicit_mode = storyboard.get("audio_mode")
    if isinstance(explicit_mode, str) and explicit_mode in VALID_AUDIO_MODES:
        audio_mode = explicit_mode
    else:
        has_speech = any(
            isinstance(s.get("spoken_script"), str) and bool(s["spoken_script"].strip())
            for s in shots
        )
        audio_mode = "narrated" if has_speech else "score_only_kinetic"

    raw_cues = storyboard.get("audio_cues")
    if isinstance(raw_cues, list) and raw_cues:
        cues = [AudioCue.model_validate(item) for item in raw_cues]
        return audio_mode, cues, total_duration_sec

    # Legacy adapter: translate music_direction + shots[].sfx_cue into AudioCue list.
    cues: list[AudioCue] = []
    music_dir = storyboard.get("music_direction")
    if isinstance(music_dir, dict) and total_duration_sec >= 0.5:
        mood = str(music_dir.get("mood") or "driving minimal electronic tension pulse").strip()
        bpm_range = str(music_dir.get("bpm_range") or "").strip()
        prompt = f"{mood}, {bpm_range} BPM, seamless loop, instrumental" if bpm_range else f"{mood}, seamless loop, instrumental"
        tags = _extract_tags(prompt)
        if bpm_range:
            bpm_nums = re.findall(r"\d{2,3}", bpm_range)
            if bpm_nums:
                tags.append(f"{bpm_nums[0]}bpm")
        cues.append(
            AudioCue(
                cue_id="bed-main",
                role="bed",
                start_sec=0.0,
                duration_sec=total_duration_sec,
                stem_duration_sec=min(10.0, max(0.5, total_duration_sec)),
                loop=True,
                gain_db=-6.0,
                prompt=prompt,
                tags=tags,
                preferred_provider="auto",
                prompt_influence=0.45,
                fade_in_sec=0.015,
                fade_out_sec=0.28,
            )
        )

    for idx, shot in enumerate(shots):
        raw_sfx = shot.get("sfx_cue")
        if not isinstance(raw_sfx, str):
            continue
        cleaned = raw_sfx.strip()
        if cleaned.lower() in _SKIP_SFX_VALUES:
            continue
        shot_id = str(shot.get("shot_id") or f"shot-{idx + 1:02d}")
        start_sec = float(shot.get("start_sec", 0.0)) if isinstance(shot.get("start_sec"), (int, float)) else 0.0
        role = _infer_role_from_text(cleaned)
        cues.append(
            AudioCue(
                cue_id=f"sfx-{shot_id}",
                role=role,
                start_sec=max(0.0, start_sec),
                duration_sec=1.2,
                loop=False,
                gain_db=-3.0 if role in ("impact", "hit") else -5.0,
                prompt=cleaned,
                tags=_extract_tags(cleaned),
                preferred_provider="auto",
                prompt_influence=0.55 if role in ("impact", "hit") else 0.45,
                fade_in_sec=0.005,
                fade_out_sec=0.15,
                shot_id=shot_id,
            )
        )

    return audio_mode, cues, total_duration_sec
