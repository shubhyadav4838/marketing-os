"""Pydantic v2 file-contract schemas shared across all Marketing OS channels."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DEFAULT_STAGES: tuple[str, ...] = (
    "02-research",
    "03-direction",
    "04-visuals",
    "04-audio",
    "05-output",
)

TargetFormat = Literal["reel", "carousel", "single_post"]
RenderMode = Literal["draft", "final"]
StageStatus = Literal["pending", "done", "done_with_fallback", "blocked"]
GateStatus = Literal["pending", "approved", "rejected"]
ConfidenceLevel = Literal["high", "medium", "directional"]


def _validate_slug(value: str) -> str:
    if not SLUG_RE.match(value):
        raise ValueError("client must be lowercase kebab-case (e.g., 'acme-labs')")
    return value


class ModelPreferences(BaseModel):
    """Optional provider/model routing constraints for a run."""

    model_config = ConfigDict(extra="forbid")

    provider_mode: str = "google_only"
    image_model: str = "gemini-nano-banana-3"
    video_model: str = "veo-3.1-lite"
    video_hero_upgrade: str | None = "veo-3.1-fast"
    max_ai_video_shots: int = Field(default=3, ge=0)
    composition_engine: str = "hyperframes"


class ReferenceNote(BaseModel):
    """Per-reference creative borrow/avoid guidance supplied in request.json."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    borrow: str = ""
    avoid: str = ""


class RunRequest(BaseModel):
    """Contract for runs/<run_id>/request.json."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    client: str
    channel: str = Field(default="instagram", min_length=1)
    target_format: TargetFormat
    render_mode: RenderMode = "draft"
    goal: str = ""
    reference_urls: list[str] = Field(default_factory=list)
    reference_notes: list[ReferenceNote] = Field(default_factory=list)
    angle_override: str | None = None
    model_preferences: ModelPreferences | None = None

    @field_validator("client")
    @classmethod
    def check_client_slug(cls, value: str) -> str:
        return _validate_slug(value)


class StageEntry(BaseModel):
    """Per-stage execution record stored inside RunState.stages."""

    model_config = ConfigDict(extra="forbid")

    status: StageStatus = "pending"
    artifacts: list[str] = Field(default_factory=list)
    updated_at: str | None = None


class ApprovalGates(BaseModel):
    """Mandatory human approval gates defined in AGENTS.md."""

    model_config = ConfigDict(extra="forbid")

    direction_to_assets: GateStatus = "pending"
    draft_to_final_render: GateStatus = "pending"
    publish_or_spend: GateStatus = "pending"


class RunState(BaseModel):
    """Contract for runs/<run_id>/state.json."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    client: str
    current_stage: str = "02-research"
    approval_gates: ApprovalGates = Field(default_factory=ApprovalGates)
    stages: dict[str, StageEntry] = Field(
        default_factory=lambda: {stage: StageEntry() for stage in DEFAULT_STAGES}
    )

    @field_validator("client")
    @classmethod
    def check_client_slug(cls, value: str) -> str:
        return _validate_slug(value)


class StageManifestBase(BaseModel):
    """Common manifest header required across all subagent stage outputs."""

    model_config = ConfigDict(extra="allow")

    run_id: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    tools_used: list[str] = Field(default_factory=list)
    fallbacks_triggered: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel
