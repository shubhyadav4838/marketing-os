"""Pluggable, conflict-free Sound Design Engine for Marketing OS."""

from __future__ import annotations

from typing import Any

from core.audio_providers.base import AudioProvider, ProviderError, ProviderRegistry
from core.audio_providers.cache import AudioCache, default_cache_dir
from core.audio_providers.elevenlabs_sfx import ElevenLabsSFXProvider
from core.audio_providers.local_catalog import LocalCatalogProvider
from core.audio_providers.mixer import render_audio_timeline
from core.audio_providers.models import (
    AudioCue,
    AudioManifest,
    AudioStemResult,
    BeatMap,
    BeatMarker,
    ProviderContext,
    cues_from_storyboard,
)
from core.audio_providers.procedural import ProceduralFallbackProvider


def build_default_registry(*, elevenlabs_client: Any | None = None) -> ProviderRegistry:
    """Build the default priority-ordered provider chain."""
    registry = ProviderRegistry()
    registry.register(LocalCatalogProvider(), priority=10)
    registry.register(ElevenLabsSFXProvider(client=elevenlabs_client), priority=20)
    # Priority 30..80 reserved for future plug-in providers (e.g., freesound, ytdlp).
    registry.register(ProceduralFallbackProvider(), priority=90)
    return registry


__all__ = [
    "AudioCache",
    "AudioCue",
    "AudioManifest",
    "AudioProvider",
    "AudioStemResult",
    "BeatMap",
    "BeatMarker",
    "ElevenLabsSFXProvider",
    "LocalCatalogProvider",
    "ProceduralFallbackProvider",
    "ProviderContext",
    "ProviderError",
    "ProviderRegistry",
    "build_default_registry",
    "cues_from_storyboard",
    "default_cache_dir",
    "render_audio_timeline",
]
