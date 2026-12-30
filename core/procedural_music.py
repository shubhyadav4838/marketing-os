"""Deterministic procedural documentary pulse music generator (48 kHz stereo WAV)."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 48_000
CHANNELS = 2
DEFAULT_BPM = 120.0
DEFAULT_DURATION_SEC = 30.0
DEFAULT_SEED = 42

# D minor / Dorian progression across 4 bars (Hz): D2, Bb1, C2, A1
BAR_BASS_HZ = (73.42, 58.27, 65.41, 55.00)
ARP_BARS_HZ = (
    (293.66, 349.23, 440.00, 523.25, 440.00, 349.23, 329.63, 440.00),
    (233.08, 293.66, 349.23, 466.16, 349.23, 293.66, 329.63, 349.23),
    (261.63, 329.63, 392.00, 523.25, 392.00, 329.63, 293.66, 392.00),
    (220.00, 261.63, 329.63, 440.00, 329.63, 293.66, 261.63, 329.63),
)


def _parse_act_peaks(raw: str) -> tuple[float, float]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) != 2:
        raise ValueError("--act-peaks must contain exactly two comma-separated fractions (e.g. '0.36,0.62')")
    p1, p2 = float(parts[0]), float(parts[1])
    if not (0.05 < p1 < p2 < 0.95):
        raise ValueError("--act-peaks must satisfy 0.05 < peak1 < peak2 < 0.95")
    return p1, p2


def _add_mono_grain(buf: np.ndarray, start_idx: int, grain: np.ndarray, gain_l: float, gain_r: float) -> None:
    if start_idx >= buf.shape[0] or grain.size == 0:
        return
    end_idx = min(buf.shape[0], start_idx + grain.size)
    length = end_idx - start_idx
    if length <= 0:
        return
    sl = grain[:length]
    buf[start_idx:end_idx, 0] += sl * gain_l
    buf[start_idx:end_idx, 1] += sl * gain_r


def _synth_kick(sr: int, dur_sec: float = 0.14) -> np.ndarray:
    t = np.arange(int(sr * dur_sec), dtype=np.float64) / sr
    freq = 46.0 + (108.0 - 46.0) * np.exp(-t * 34.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    env = np.minimum(1.0, t / 0.003) * np.exp(-t * 19.0)
    return 0.65 * np.sin(phase) * env


def _synth_sub_pulse(freq_hz: float, sr: int, dur_sec: float) -> np.ndarray:
    t = np.arange(int(sr * dur_sec), dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * 5.2)
    wave_sig = np.sin(2.0 * np.pi * freq_hz * t) + 0.18 * np.sin(2.0 * np.pi * (freq_hz * 2.0) * t)
    return 0.42 * wave_sig * env


def _synth_pluck(freq_hz: float, sr: int, dur_sec: float, brightness: float = 0.25) -> np.ndarray:
    t = np.arange(int(sr * dur_sec), dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.005) * np.exp(-t * 13.5)
    sig = (
        np.sin(2.0 * np.pi * freq_hz * t)
        + brightness * np.sin(2.0 * np.pi * (freq_hz * 2.0) * t) * np.exp(-t * 18.0)
    )
    return 0.24 * sig * env


def _synth_shaker(rng: np.random.Generator, sr: int, accent: float = 1.0) -> np.ndarray:
    n = int(sr * 0.032)
    t = np.arange(n, dtype=np.float64) / sr
    noise = rng.standard_normal(n + 1)
    hp = np.diff(noise)
    env = np.minimum(1.0, t / 0.002) * np.exp(-t * 95.0)
    return (0.055 * accent) * hp * env


def _build_act_envelope(total_samples: int, p1: float, p2: float) -> np.ndarray:
    u = np.linspace(0.0, 1.0, total_samples, dtype=np.float64)
    env = np.empty_like(u)
    m1 = u < p1
    m2 = (u >= p1) & (u < p2)
    m3 = u >= p2
    env[m1] = 0.66 + 0.14 * (u[m1] / p1)
    env[m2] = 0.80 + 0.14 * ((u[m2] - p1) / (p2 - p1))
    env[m3] = 0.94 + 0.06 * np.sin(np.pi * np.minimum(1.0, (u[m3] - p2) / max(1e-6, 1.0 - p2)))

    # Clickless 15ms intro fade and crisp <=0.30s outro fade to preserve <0.4s edge silence.
    fade_in = min(total_samples, int(0.015 * SAMPLE_RATE))
    fade_out = min(total_samples, int(0.28 * SAMPLE_RATE))
    if fade_in > 0:
        env[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    return env


def synthesize_pulse_track(
    *,
    duration_sec: float = DEFAULT_DURATION_SEC,
    bpm: float = DEFAULT_BPM,
    seed: int = DEFAULT_SEED,
    act_peaks: tuple[float, float] = (0.36, 0.62),
) -> np.ndarray:
    """Synthesize a deterministic driving documentary pulse track as float64 stereo [-1, 1]."""
    if duration_sec <= 0.2:
        raise ValueError("duration_sec must be > 0.2")
    if not (60.0 <= bpm <= 200.0):
        raise ValueError("bpm must be within 60..200")

    total_samples = max(1, int(round(duration_sec * SAMPLE_RATE)))
    buf = np.zeros((total_samples, CHANNELS), dtype=np.float64)
    rng = np.random.default_rng(seed)

    step_sec = 60.0 / bpm / 4.0  # 16th-note grid
    step_samples = step_sec * SAMPLE_RATE
    total_steps = int(np.ceil(total_samples / step_samples))

    kick_grain = _synth_kick(SAMPLE_RATE)
    p1, p2 = act_peaks

    for step_idx in range(total_steps):
        pos = int(round(step_idx * step_samples))
        if pos >= total_samples:
            break
        progress = pos / total_samples
        bar_idx = (step_idx // 16) % len(BAR_BASS_HZ)
        step_in_bar = step_idx % 16

        # Act 1: quarter kick + 8th arp; Act 2/3: tighter 16th tension + crisp off-beat pulse.
        in_act2 = progress >= p1
        in_act3 = progress >= p2

        if step_in_bar % 4 == 0:
            _add_mono_grain(buf, pos, kick_grain, 0.92, 0.92)
            sub = _synth_sub_pulse(BAR_BASS_HZ[bar_idx], SAMPLE_RATE, step_sec * 3.8)
            _add_mono_grain(buf, pos, sub, 0.85, 0.85)
        elif in_act2 and step_in_bar in (6, 14):
            sub_push = _synth_sub_pulse(BAR_BASS_HZ[bar_idx] * 1.5, SAMPLE_RATE, step_sec * 1.9)
            _add_mono_grain(buf, pos, sub_push, 0.48, 0.48)

        play_arp = (step_in_bar % 2 == 0) or (in_act2 and (step_in_bar % 2 == 1) and ((step_in_bar + bar_idx) % 3 != 0))
        if play_arp:
            note_hz = ARP_BARS_HZ[bar_idx][(step_in_bar // 2 + (1 if step_in_bar % 2 else 0)) % 8]
            brightness = 0.34 if in_act3 else (0.24 if in_act2 else 0.16)
            pluck = _synth_pluck(note_hz, SAMPLE_RATE, step_sec * (1.5 if in_act2 else 2.2), brightness=brightness)
            pan = 0.18 if (step_idx % 2 == 0) else -0.18
            _add_mono_grain(buf, pos, pluck, 1.0 - pan, 1.0 + pan)

        if in_act3 and step_in_bar == 0:
            high_accent = _synth_pluck(ARP_BARS_HZ[bar_idx][0] * 2.0, SAMPLE_RATE, step_sec * 3.4, brightness=0.14)
            _add_mono_grain(buf, pos, high_accent, 0.55, 0.65)

        if (step_in_bar % 2 == 1) or in_act2:
            shaker_accent = 1.15 if (step_in_bar % 4 == 2) else (0.65 if step_in_bar % 2 == 1 else 0.40)
            shaker = _synth_shaker(rng, SAMPLE_RATE, accent=shaker_accent)
            s_pan = -0.12 if (step_idx % 2 == 0) else 0.12
            _add_mono_grain(buf, pos, shaker, 1.0 - s_pan, 1.0 + s_pan)

    env = _build_act_envelope(total_samples, p1, p2)
    buf *= env[:, None]

    # Soft saturate peaks gently then normalize peak cleanly to -1.8 dBFS (0.8128 FS).
    buf = np.tanh(buf * 1.15)
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-8:
        buf *= 0.8128 / peak
    if not np.isfinite(buf).all():
        raise RuntimeError("Non-finite audio samples generated")
    return np.clip(buf, -1.0, 1.0)


def write_wav_atomic(path: Path, stereo: np.ndarray) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm16 = np.round(stereo * 32767.0).astype("<i2")
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm16.tobytes())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    peak = float(np.max(np.abs(stereo)))
    peak_dbfs = round(20.0 * float(np.log10(max(peak, 1e-9))), 2)
    return {
        "output_path": path.as_posix(),
        "duration_sec": round(stereo.shape[0] / SAMPLE_RATE, 3),
        "sample_rate_hz": SAMPLE_RATE,
        "channels": CHANNELS,
        "peak_dbfs": peak_dbfs,
    }


def run_self_test() -> dict[str, Any]:
    stereo = synthesize_pulse_track(duration_sec=4.0, bpm=120.0, seed=42)
    with tempfile.TemporaryDirectory() as tmpdir:
        test_wav = Path(tmpdir) / "self_test.wav"
        meta = write_wav_atomic(test_wav, stereo)
        with wave.open(str(test_wav), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 48_000
            dur = wf.getnframes() / wf.getframerate()
            assert abs(dur - 4.0) < 0.01
    rms = float(np.sqrt(np.mean(stereo ** 2)))
    rms_dbfs = round(20.0 * float(np.log10(max(rms, 1e-9))), 2)
    assert meta["peak_dbfs"] <= -0.5
    assert float(np.max(np.abs(stereo[: int(0.15 * SAMPLE_RATE)]))) > 0.01
    assert float(np.max(np.abs(stereo[-int(0.35 * SAMPLE_RATE) :]))) > 0.01
    return {"self_test": "passed", "rms_dbfs": rms_dbfs, **meta}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic 48kHz documentary pulse music synthesizer")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SEC, help="Duration in seconds")
    parser.add_argument("--bpm", type=float, default=DEFAULT_BPM, help="Tempo in BPM (recommended 118-122)")
    parser.add_argument("--out", type=Path, default=None, help="Output stereo WAV path")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic RNG seed")
    parser.add_argument("--act-peaks", default="0.36,0.62", help="Normalized Act 2/3 ramp positions")
    parser.add_argument("--self-test", action="store_true", help="Run deterministic offline audio verification")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        print(json.dumps(run_self_test(), indent=2))
        return 0
    if args.out is None:
        raise SystemExit("--out is required unless --self-test is passed")

    peaks = _parse_act_peaks(args.act_peaks)
    stereo = synthesize_pulse_track(
        duration_sec=args.duration,
        bpm=args.bpm,
        seed=args.seed,
        act_peaks=peaks,
    )
    result = write_wav_atomic(args.out, stereo)
    result["bpm"] = args.bpm
    result["seed"] = args.seed
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
