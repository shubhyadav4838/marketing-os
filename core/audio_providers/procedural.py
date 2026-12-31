"""Last-resort offline procedural audio provider (48 kHz stereo PCM16 WAV)."""

from __future__ import annotations

import hashlib
import re

import numpy as np

from core.audio_providers.models import AudioCue, AudioStemResult, ProviderContext, VALID_AUDIO_ROLES
from core.procedural_music import CHANNELS, SAMPLE_RATE, synthesize_pulse_track, write_wav_atomic

_BPM_RE = re.compile(r"\b(\d{2,3})\s*bpm\b", re.IGNORECASE)


def _deterministic_seed(cue_id: str) -> int:
    digest = hashlib.sha256(cue_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


def _extract_bpm(cue: AudioCue) -> float:
    text = " ".join([cue.prompt, *cue.tags])
    match = _BPM_RE.search(text)
    if match:
        val = float(match.group(1))
        if 60.0 <= val <= 200.0:
            return val
    return 120.0


def _synth_riser(duration_sec: float, seed: int) -> np.ndarray:
    n = max(1, int(round(duration_sec * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = t / max(duration_sec, 1e-6)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((n, CHANNELS))
    freq = 65.0 + 320.0 * (u ** 2.2)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    sub = np.sin(phase) * 0.55 + np.sin(phase * 2.0) * 0.25
    env = 0.08 + 0.82 * (u ** 2.0)
    fade_in = min(n, int(0.015 * SAMPLE_RATE))
    fade_out = min(n, int(0.04 * SAMPLE_RATE))
    if fade_in > 0:
        env[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    sig = (noise * 0.25 + sub[:, None]) * env[:, None]
    peak = float(np.max(np.abs(sig)))
    if peak > 1e-8:
        sig *= 0.78 / peak
    return np.clip(sig, -1.0, 1.0)


def _synth_impact(duration_sec: float, seed: int) -> np.ndarray:
    n = max(1, int(round(duration_sec * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(seed)
    freq = 34.0 + (95.0 - 34.0) * np.exp(-t * 7.5)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    sub = np.sin(phase) * np.exp(-t * 2.4)
    punch = rng.standard_normal(n) * np.exp(-t * 22.0) * 0.35
    attack = np.minimum(1.0, t / 0.003)
    mono = (sub * 0.85 + punch) * attack
    sig = np.column_stack([mono, mono])
    fade_out = min(n, int(0.08 * SAMPLE_RATE))
    if fade_out > 0:
        sig[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]
    sig = np.tanh(sig * 1.4)
    peak = float(np.max(np.abs(sig)))
    if peak > 1e-8:
        sig *= 0.85 / peak
    return np.clip(sig, -1.0, 1.0)


def _synth_hit(duration_sec: float, seed: int) -> np.ndarray:
    n = max(1, int(round(duration_sec * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(seed)
    freq = 48.0 + (140.0 - 48.0) * np.exp(-t * 28.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    thump = np.sin(phase) * np.exp(-t * 14.0)
    metal = (
        np.sin(2.0 * np.pi * 1800.0 * t) * 0.14
        + np.sin(2.0 * np.pi * 2700.0 * t) * 0.10
        + np.sin(2.0 * np.pi * 4100.0 * t) * 0.08
    ) * np.exp(-t * 42.0)
    click = rng.standard_normal(n) * np.exp(-t * 60.0) * 0.25
    attack = np.minimum(1.0, t / 0.002)
    mono = (thump * 0.75 + metal + click) * attack
    sig = np.column_stack([mono, mono])
    peak = float(np.max(np.abs(sig)))
    if peak > 1e-8:
        sig *= 0.82 / peak
    return np.clip(sig, -1.0, 1.0)


def _synth_transition(duration_sec: float, seed: int) -> np.ndarray:
    n = max(1, int(round(duration_sec * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = t / max(duration_sec, 1e-6)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    bell = np.sin(np.pi * u) ** 1.6
    # Simple moving-average smooth gives airy low-pass whoosh without scipy.
    kernel = np.ones(11, dtype=np.float64) / 11.0
    whoosh = np.convolve(noise, kernel, mode="same") * bell
    pan_l = np.sqrt(np.clip(1.0 - u, 0.0, 1.0))
    pan_r = np.sqrt(np.clip(u, 0.0, 1.0))
    sig = np.column_stack([whoosh * pan_l, whoosh * pan_r])
    peak = float(np.max(np.abs(sig)))
    if peak > 1e-8:
        sig *= 0.72 / peak
    return np.clip(sig, -1.0, 1.0)


class ProceduralFallbackProvider:
    """Always-available offline synthesizer for beds and SFX stems."""

    name = "procedural_fallback"
    supported_roles = VALID_AUDIO_ROLES

    def is_available(self, ctx: ProviderContext) -> tuple[bool, str | None]:
        return True, None

    def estimate_credits(self, cue: AudioCue) -> int:
        return 0

    def resolve(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        stem_dur = float(cue.stem_duration_sec or cue.duration_sec)
        stem_dur = max(0.3, min(120.0, stem_dur))
        seed = _deterministic_seed(cue.cue_id)

        if cue.role in ("bed", "ambience"):
            bpm = _extract_bpm(cue)
            stereo = synthesize_pulse_track(duration_sec=stem_dur, bpm=bpm, seed=seed)
        elif cue.role == "riser":
            stereo = _synth_riser(stem_dur, seed)
        elif cue.role == "impact":
            stereo = _synth_impact(stem_dur, seed)
        elif cue.role == "transition":
            stereo = _synth_transition(stem_dur, seed)
        else:
            stereo = _synth_hit(stem_dur, seed)

        out_path = ctx.out_dir / "stems" / f"{cue.cue_id}_proc.wav"
        meta = write_wav_atomic(out_path, stereo)
        ctx.fallbacks_triggered.append(f"procedural_fallback:{cue.cue_id}")

        return AudioStemResult(
            cue_id=cue.cue_id,
            role=cue.role,
            provider=self.name,
            file_path=out_path.as_posix(),
            sample_rate_hz=SAMPLE_RATE,
            duration_sec=meta["duration_sec"],
            cache_hit=False,
            estimated_credits=0,
            actual_credits=0,
            metadata={"synthesized": True, **meta},
        )
