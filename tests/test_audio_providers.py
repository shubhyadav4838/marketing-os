"""Offline unit and real local FFmpeg smoke tests for core.audio_providers (0 live credits)."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import unittest
import warnings
import wave
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

from core import elevenlabs_audio
from core.audio_providers import (
    AudioCache,
    AudioCue,
    ElevenLabsSFXProvider,
    LocalCatalogProvider,
    ProceduralFallbackProvider,
    ProviderContext,
    ProviderRegistry,
    cues_from_storyboard,
    render_audio_timeline,
)
from core.audio_providers.mixer import _probe_audio
from core.media_qa import _measure_edge_silence, _measure_loudness


class _FakeHttpError(Exception):
    def __init__(self, status_code: int, message: str = "boom") -> None:
        super().__init__(message)
        self.status_code = status_code


class _FakeRawResponse:
    def __init__(self, chunks: list[bytes], headers: dict[str, str] | None = None) -> None:
        self.data = iter(chunks)
        self.headers = headers or {}


class _FakeSFXRawAPI:
    def __init__(self, handler: Any) -> None:
        self._handler = handler

    @contextlib.contextmanager
    def convert(self, **kwargs: Any):
        res = self._handler(**kwargs)
        yield res


class _FakeSFXAPI:
    def __init__(self, handler: Any, *, use_raw: bool = True) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []
        if use_raw:
            self.with_raw_response = _FakeSFXRawAPI(self._wrapped)

    def _wrapped(self, **kwargs: Any) -> _FakeRawResponse:
        self.calls.append(kwargs)
        return self._handler(**kwargs)

    def convert(self, **kwargs: Any):
        self.calls.append(kwargs)
        return self._handler(**kwargs)


class _FakeElevenLabsClient:
    def __init__(self, handler: Any, *, use_raw: bool = True) -> None:
        self.text_to_sound_effects = _FakeSFXAPI(handler, use_raw=use_raw)


def _write_synthetic_wav(path: Path, *, duration_sec: float = 1.0, freq_hz: float = 220.0, amp: float = 0.4) -> Path:
    sr = 48_000
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float64) / sr
    # Speech-like amplitude envelope so loudness/silence checks behave realistically.
    mod = 0.4 + 0.6 * np.abs(np.sin(2.0 * np.pi * 2.5 * t))
    sig = np.sin(2.0 * np.pi * freq_hz * t) * amp * mod
    stereo = np.column_stack([sig, sig])
    pcm16 = np.round(np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return path


def _make_registry(client: Any | None = None) -> ProviderRegistry:
    reg = ProviderRegistry()
    reg.register(LocalCatalogProvider(), priority=10)
    reg.register(ElevenLabsSFXProvider(client=client), priority=20)
    reg.register(ProceduralFallbackProvider(), priority=90)
    return reg


class TestElevenLabsGuardrails(unittest.TestCase):
    def test_sfx_v3_payload_and_credit_header_extraction(self) -> None:
        client = _FakeElevenLabsClient(
            lambda **kw: _FakeRawResponse([b"ID3" + b"\x11" * 1024], headers={"Character-Cost": "42"})
        )
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "hit.mp3"
            res = elevenlabs_audio.generate_sfx(
                "Punchy dark sub impact",
                out,
                duration_seconds=1.0,
                prompt_influence=0.65,
                loop=True,
                client=client,
            )
            self.assertTrue(out.is_file())
            self.assertGreater(res["size_bytes"], 1000)
            self.assertEqual(res["model_id"], "eleven_text_to_sound_v3")
            self.assertEqual(res["output_format"], "mp3_44100_128")
            self.assertEqual(res["estimated_credits"], 40)
            self.assertEqual(res["actual_credits"], 42)
            sent = client.text_to_sound_effects.calls[0]
            self.assertEqual(sent["model_id"], "eleven_text_to_sound_v3")
            self.assertEqual(sent["output_format"], "mp3_44100_128")
            self.assertEqual(sent["duration_seconds"], 1.0)
            self.assertEqual(sent["prompt_influence"], 0.65)
            self.assertTrue(sent["loop"])
            self.assertIn("timeout_in_seconds", sent["request_options"])

    def test_validation_bounds_and_free_tier_format_rejection(self) -> None:
        client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b"abc"]))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bad.mp3"
            with patch.dict(os.environ, {"ELEVENLABS_ALLOW_PAID_FORMATS": ""}, clear=False):
                for bad_fmt in ("mp3_44100_192", "pcm_44100", "wav_48000"):
                    with self.assertRaises(ValueError):
                        elevenlabs_audio.generate_sfx("boom", out, output_format=bad_fmt, client=client)
            with self.assertRaises(ValueError):
                elevenlabs_audio.generate_sfx("boom", out, duration_seconds=0.2, client=client)
            with self.assertRaises(ValueError):
                elevenlabs_audio.generate_sfx("boom", out, duration_seconds=31.0, client=client)
            with self.assertRaises(ValueError):
                elevenlabs_audio.generate_sfx("boom", out, prompt_influence=1.2, client=client)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                elevenlabs_audio.generate_sfx(
                    "legacy",
                    out,
                    duration_seconds=1.0,
                    model_id="eleven_text_to_sound_v2",
                    client=client,
                )
                self.assertTrue(any("deprecated" in str(w.message).lower() for w in caught))

    def test_generate_music_guarded_on_free_tier(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with patch.dict(os.environ, {"ELEVENLABS_MUSIC_PAID": ""}, clear=False):
                with self.assertRaises(elevenlabs_audio.ElevenLabsAPIError) as ctx:
                    elevenlabs_audio.generate_music("dark synth", Path(td) / "bg.mp3", music_length_ms=5000)
                self.assertEqual(ctx.exception.status_code, 402)
                self.assertEqual(ctx.exception.reason_code, "paid_plan_required")

    def test_empty_audio_stream_leaves_no_file_or_tmp(self) -> None:
        client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b"", b""]))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "empty.mp3"
            with self.assertRaises(elevenlabs_audio.ElevenLabsAPIError) as ctx:
                elevenlabs_audio.generate_sfx("empty", out, duration_seconds=1.0, client=client)
            self.assertEqual(ctx.exception.reason_code, "empty_audio")
            self.assertFalse(out.exists())
            self.assertEqual(list(Path(td).glob("*.tmp*")), [])


class TestProviderRoutingAndCache(unittest.TestCase):
    def test_cache_deduplicates_six_identical_hits_to_one_api_call(self) -> None:
        client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b"ID3" + b"\x22" * 512]))
        reg = _make_registry(client=client)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            ctx = ProviderContext(
                out_dir=tmp / "out",
                cache_dir=tmp / "cache",
                repo_root=tmp / "repo",
                credit_budget_ceiling=1500,
            )
            for idx in range(6):
                cue = AudioCue(
                    cue_id=f"hit-polarity-{idx:02d}",
                    role="hit",
                    start_sec=0.5 + idx * 1.0,
                    duration_sec=1.0,
                    gain_db=-1.5 - idx * 0.1,
                    prompt="Punchy cinematic sub-bass impact with crisp metallic snap",
                    prompt_influence=0.65,
                    shot_id=f"shot-{idx + 1:02d}",
                )
                res = reg.resolve_cue(cue, ctx)
                self.assertEqual(res.provider, "elevenlabs_sfx")
                if idx == 0:
                    self.assertFalse(res.cache_hit)
                else:
                    self.assertTrue(res.cache_hit)

            self.assertEqual(len(client.text_to_sound_effects.calls), 1)
            self.assertEqual(ctx.cache_hits, 5)
            self.assertEqual(ctx.cache_misses, 1)
            self.assertEqual(ctx.estimated_credits, 40)

    def test_error_fallback_chain_401_402_422_429_timeout_empty_budget(self) -> None:
        scenarios = [
            ("401", _FakeHttpError(401, "unauthorized"), "auth_error"),
            ("402", _FakeHttpError(402, "payment required"), "paid_plan_required"),
            ("422", _FakeHttpError(422, "unprocessable"), "invalid_params"),
            ("429", _FakeHttpError(429, "rate limit"), "rate_limited"),
            ("timeout", TimeoutError("timed out"), "timeout"),
        ]
        for label, exc_to_raise, expected_reason in scenarios:
            def _raise(**kw: Any) -> Any:
                raise exc_to_raise

            client = _FakeElevenLabsClient(_raise)
            reg = _make_registry(client=client)
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                ctx = ProviderContext(
                    out_dir=tmp / "out",
                    cache_dir=tmp / "cache",
                    repo_root=tmp / "repo",
                    retry_delay_sec=0.0,
                )
                cue = AudioCue(
                    cue_id=f"cue-{label}",
                    role="impact",
                    start_sec=0.0,
                    duration_sec=1.0,
                    prompt=f"test impact {label}",
                )
                res = reg.resolve_cue(cue, ctx)
                self.assertEqual(res.provider, "procedural_fallback", label)
                self.assertTrue(Path(res.file_path).is_file(), label)
                self.assertTrue(
                    any(f"elevenlabs_sfx:{expected_reason}" in fb for fb in ctx.fallbacks_triggered),
                    f"{label}: {ctx.fallbacks_triggered}",
                )
                self.assertEqual(list((tmp / "out").rglob("*.tmp*")), [])

        # Empty stream fallback
        empty_client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b""]))
        reg = _make_registry(client=empty_client)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            ctx = ProviderContext(out_dir=tmp / "out", cache_dir=tmp / "cache", repo_root=tmp / "repo")
            cue = AudioCue(cue_id="cue-empty", role="hit", start_sec=0.0, duration_sec=0.8, prompt="empty hit")
            res = reg.resolve_cue(cue, ctx)
            self.assertEqual(res.provider, "procedural_fallback")
            self.assertTrue(any("empty_audio" in fb for fb in ctx.fallbacks_triggered))

        # Budget ceiling fallback
        paid_client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b"ID3" + b"\x01" * 100]))
        reg = _make_registry(client=paid_client)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            ctx = ProviderContext(
                out_dir=tmp / "out",
                cache_dir=tmp / "cache",
                repo_root=tmp / "repo",
                credit_budget_ceiling=30,
            )
            cue = AudioCue(cue_id="cue-budget", role="impact", start_sec=0.0, duration_sec=1.0, prompt="expensive")
            res = reg.resolve_cue(cue, ctx)
            self.assertEqual(res.provider, "procedural_fallback")
            self.assertEqual(len(paid_client.text_to_sound_effects.calls), 0)
            self.assertTrue(any("budget_exceeded" in fb for fb in ctx.fallbacks_triggered))

    def test_local_catalog_precedence(self) -> None:
        client = _FakeElevenLabsClient(lambda **kw: _FakeRawResponse([b"ID3" + b"\x99" * 200]))
        reg = _make_registry(client=client)
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            client_audio = repo / "brands" / "acme" / "assets" / "audio"
            core_sfx = repo / "core" / "assets" / "sfx"
            client_wav = _write_synthetic_wav(client_audio / "hero-hit.wav", duration_sec=0.6)
            core_wav = _write_synthetic_wav(core_sfx / "core-hit.wav", duration_sec=0.6)
            (core_sfx / "catalog.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "effects": [
                            {
                                "id": "hero-hit",
                                "file": "core-hit.wav",
                                "role": "hit",
                                "tags": ["hero", "impact"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ctx = ProviderContext(
                out_dir=Path(td) / "out",
                cache_dir=Path(td) / "cache",
                client="acme",
                repo_root=repo,
            )
            cue = AudioCue(
                cue_id="hero-hit",
                role="hit",
                start_sec=0.0,
                duration_sec=0.6,
                prompt="hero impact",
                tags=["hero"],
            )
            # Client asset wins over core catalog and ElevenLabs.
            res = reg.resolve_cue(cue, ctx)
            self.assertEqual(res.provider, "local_catalog")
            self.assertEqual(Path(res.file_path), client_wav)
            self.assertEqual(len(client.text_to_sound_effects.calls), 0)

            # Without client slug, core catalog wins over ElevenLabs.
            ctx_no_client = ProviderContext(
                out_dir=Path(td) / "out2",
                cache_dir=Path(td) / "cache",
                client=None,
                repo_root=repo,
            )
            res2 = reg.resolve_cue(cue, ctx_no_client)
            self.assertEqual(res2.provider, "local_catalog")
            self.assertEqual(Path(res2.file_path), core_wav)
            self.assertEqual(len(client.text_to_sound_effects.calls), 0)

    def test_legacy_storyboard_adapter_and_cache_corrupt_eviction(self) -> None:
        legacy = {
            "run_id": "legacy_run",
            "target_duration_sec": 8.0,
            "music_direction": {"mood": "tense minimal pulse", "bpm_range": "118-122"},
            "shots": [
                {"shot_id": "shot-01", "start_sec": 0.0, "duration_sec": 4.0, "spoken_script": "", "sfx_cue": "subtle riser"},
                {"shot_id": "shot-02", "start_sec": 4.0, "duration_sec": 4.0, "spoken_script": "", "sfx_cue": "deep sub impact drop"},
            ],
        }
        mode, cues, total_dur = cues_from_storyboard(legacy)
        self.assertEqual(mode, "score_only_kinetic")
        self.assertEqual(total_dur, 8.0)
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[0].role, "bed")
        self.assertTrue(cues[0].loop)
        self.assertEqual(cues[1].role, "riser")
        self.assertEqual(cues[2].role, "impact")

        with tempfile.TemporaryDirectory() as td:
            cache = AudioCache(Path(td) / "cache")
            pdir = Path(td) / "cache" / "elevenlabs_sfx"
            pdir.mkdir(parents=True)
            (pdir / "deadkey.meta.json").write_text("{corrupt", encoding="utf-8")
            self.assertIsNone(cache.get("elevenlabs_sfx", "deadkey"))
            self.assertFalse((pdir / "deadkey.meta.json").exists())


class TestFFmpegMixerSmoke(unittest.TestCase):
    def _teaser_storyboard(self) -> dict[str, Any]:
        return {
            "run_id": "smoke_teaser",
            "audio_mode": "score_only_kinetic",
            "target_duration_sec": 6.0,
            "beat_map": {"bpm": 120},
            "audio_cues": [
                {
                    "cue_id": "bed-pulse",
                    "role": "bed",
                    "start_sec": 0.0,
                    "duration_sec": 6.0,
                    "stem_duration_sec": 3.0,
                    "loop": True,
                    "gain_db": -3.0,
                    "prompt": "dark architectural pulse 120 bpm",
                    "tags": ["120bpm", "dark"],
                    "fade_in_sec": 0.015,
                    "fade_out_sec": 0.25,
                },
                {
                    "cue_id": "riser-01",
                    "role": "riser",
                    "start_sec": 1.0,
                    "duration_sec": 1.2,
                    "gain_db": -2.0,
                    "prompt": "cinematic tension riser",
                },
                {
                    "cue_id": "impact-01",
                    "role": "impact",
                    "start_sec": 2.2,
                    "duration_sec": 1.5,
                    "gain_db": 0.0,
                    "prompt": "deep sub-bass impact drop",
                },
            ],
            "shots": [
                {"shot_id": "shot-01", "start_sec": 0.0, "end_sec": 2.2, "duration_sec": 2.2, "spoken_script": ""},
                {"shot_id": "shot-02", "start_sec": 2.2, "end_sec": 6.0, "duration_sec": 3.8, "spoken_script": ""},
            ],
        }

    def test_zero_vo_render_utf8_bom_and_sfx_only_stem(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sb_path = tmp / "storyboard.json"
            sb_path.write_text(json.dumps(self._teaser_storyboard(), indent=2), encoding="utf-8-sig")
            out_dir = tmp / "04-audio"
            manifest = render_audio_timeline(
                sb_path,
                out_dir,
                cache_dir=tmp / "cache",
                offline=True,
                export_sfx_only=True,
            )
            master = out_dir / "master_mix.wav"
            sfx_only = out_dir / "sfx_only.wav"
            beat_map = out_dir / "beat_map.json"
            self.assertTrue(master.is_file())
            self.assertTrue(sfx_only.is_file())
            self.assertTrue(beat_map.is_file())
            self.assertIn("sfx_only_stem", manifest["artifacts"])
            self.assertIn("procedural_fallback", manifest["providers_used"])
            self.assertTrue(manifest["fallbacks_triggered"])

            specs = manifest["measured_specs"]
            self.assertEqual(specs["sample_rate_hz"], 48_000)
            self.assertEqual(specs["channels"], 2)
            self.assertAlmostEqual(specs["duration_sec"], 6.0, delta=0.15)
            self.assertIsNotNone(specs["integrated_lufs"])
            self.assertGreaterEqual(specs["integrated_lufs"], -16.5)
            self.assertLessEqual(specs["integrated_lufs"], -11.5)
            self.assertLessEqual(specs["true_peak_dbtp"], -1.0)
            self.assertLessEqual(specs["leading_silence_sec"], 0.15)
            self.assertLessEqual(specs["trailing_silence_sec"], 1.5)

            sfx_probe = _probe_audio(sfx_only)
            self.assertEqual(sfx_probe["sample_rate_hz"], 48_000)
            self.assertEqual(sfx_probe["channels"], 2)
            self.assertAlmostEqual(sfx_probe["duration_sec"], 6.0, delta=0.15)

            bm = json.loads(beat_map.read_text(encoding="utf-8"))
            self.assertEqual(len(bm["markers"]), 3)
            self.assertEqual(bm["audio_mode"], "score_only_kinetic")

            # Verify SFX-only stem has negligible energy in the bed-only 0.0-0.8s window.
            with wave.open(str(sfx_only), "rb") as wf:
                raw = np.frombuffer(wf.readframes(int(0.8 * 48_000)), dtype="<i2").astype(np.float64) / 32768.0
            with wave.open(str(master), "rb") as wf:
                raw_m = np.frombuffer(wf.readframes(int(0.8 * 48_000)), dtype="<i2").astype(np.float64) / 32768.0
            self.assertLess(float(np.sqrt(np.mean(raw ** 2))), 0.01)
            self.assertGreater(float(np.sqrt(np.mean(raw_m ** 2))), 0.05)

    def test_narrated_mode_sidechain_duck_and_loudness(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sb = self._teaser_storyboard()
            sb["run_id"] = "smoke_narrated"
            sb["audio_mode"] = "narrated"
            sb_path = tmp / "storyboard.json"
            sb_path.write_text(json.dumps(sb, indent=2), encoding="utf-8")
            vo_path = _write_synthetic_wav(tmp / "vo.wav", duration_sec=6.0, freq_hz=185.0, amp=0.5)
            out_dir = tmp / "04-audio"
            manifest = render_audio_timeline(
                sb_path,
                out_dir,
                vo_path=vo_path,
                cache_dir=tmp / "cache",
                offline=True,
            )
            master = out_dir / "master_mix.wav"
            self.assertTrue(master.is_file())
            self.assertEqual(manifest["audio_mode"], "narrated")
            lufs, tp, err = _measure_loudness(master)
            self.assertIsNone(err)
            self.assertAlmostEqual(lufs, -14.0, delta=2.5)
            self.assertLessEqual(tp, -1.0)
            lead_sil, _trail_sil, s_err = _measure_edge_silence(master, 6.0)
            self.assertIsNone(s_err)
            self.assertLessEqual(lead_sil, 0.15)


if __name__ == "__main__":
    unittest.main()
