"""Add-On C pluggability contract test proving zero conflicts with a second provider."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.audio_providers import (
    AudioCache,
    AudioCue,
    AudioStemResult,
    ElevenLabsSFXProvider,
    ProceduralFallbackProvider,
    ProviderContext,
    ProviderError,
    ProviderRegistry,
)


class MockFreesoundProvider:
    """Dummy future CC0 provider implementing the AudioProvider protocol."""

    name = "mock_freesound"
    supported_roles = frozenset({"bed", "riser", "impact", "hit", "transition", "ambience"})

    def __init__(self, *, available: bool = True, fail_429: bool = False) -> None:
        self._available = available
        self._fail_429 = fail_429
        self.calls = 0

    def is_available(self, ctx: ProviderContext) -> tuple[bool, str | None]:
        if not self._available:
            return False, "FREESOUND_API_KEY not set"
        return True, None

    def estimate_credits(self, cue: AudioCue) -> int:
        return 0

    def resolve(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        self.calls += 1
        if self._fail_429:
            raise ProviderError(self.name, "rate_limited", "mock 429", status_code=429)
        cache = AudioCache(ctx.cache_dir)
        key = cache.compute_key(
            provider=self.name,
            model_id="cc0-v1",
            output_format="mp3",
            prompt=cue.prompt,
            stem_duration_sec=cue.stem_duration_sec or cue.duration_sec,
            loop=cue.loop,
            prompt_influence=cue.prompt_influence,
        )
        src = ctx.out_dir / "_tmp" / f"{cue.cue_id}.fs.mp3"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(b"FS_MOCK_AUDIO" * 32)
        cached = cache.put(self.name, key, src, "mp3", {"source": "mock_freesound"})
        src.unlink(missing_ok=True)
        return AudioStemResult(
            cue_id=cue.cue_id,
            role=cue.role,
            provider=self.name,
            file_path=cached.as_posix(),
            cache_hit=False,
            cache_key=key,
            estimated_credits=0,
            actual_credits=0,
        )


class TestAudioPluggability(unittest.TestCase):
    def test_zero_cache_collision_and_same_cue_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cache = AudioCache(tmp / "cache")
            fs_prov = MockFreesoundProvider(available=True)

            reg = ProviderRegistry()
            reg.register(fs_prov, priority=30)
            reg.register(ProceduralFallbackProvider(), priority=90)

            # Same AudioCue works with zero schema changes across providers.
            cue_fs = AudioCue(
                cue_id="hit-01",
                role="hit",
                start_sec=0.5,
                duration_sec=1.0,
                prompt="dark metallic snap",
                preferred_provider="mock_freesound",
            )
            ctx = ProviderContext(out_dir=tmp / "out", cache_dir=tmp / "cache", repo_root=tmp / "repo")
            res_fs = reg.resolve_cue(cue_fs, ctx)
            self.assertEqual(res_fs.provider, "mock_freesound")
            self.assertIn("mock_freesound", res_fs.file_path)

            el_key = cache.compute_key(
                provider="elevenlabs_sfx",
                model_id="eleven_text_to_sound_v3",
                output_format="mp3_44100_128",
                prompt=cue_fs.prompt,
                stem_duration_sec=cue_fs.duration_sec,
                loop=cue_fs.loop,
                prompt_influence=cue_fs.prompt_influence,
            )
            self.assertNotEqual(res_fs.cache_key, el_key)
            self.assertEqual(cache.inspect()["providers"]["mock_freesound"]["entries"], 1)

    def test_unavailable_plugin_skipped_silently_and_429_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            reg_unavail = ProviderRegistry()
            reg_unavail.register(ElevenLabsSFXProvider(client=None), priority=20)
            reg_unavail.register(MockFreesoundProvider(available=False), priority=30)
            reg_unavail.register(ProceduralFallbackProvider(), priority=90)

            cue_auto = AudioCue(
                cue_id="hit-auto",
                role="hit",
                start_sec=0.0,
                duration_sec=0.8,
                prompt="snap",
            )
            ctx = ProviderContext(
                out_dir=tmp / "out1",
                cache_dir=tmp / "cache",
                repo_root=tmp / "repo",
                offline=True,
            )
            res = reg_unavail.resolve_cue(cue_auto, ctx)
            self.assertEqual(res.provider, "procedural_fallback")
            self.assertFalse(any("mock_freesound" in fb for fb in ctx.fallbacks_triggered))

            # Explicit preferred mock_freesound failing with 429 degrades cleanly.
            reg_429 = ProviderRegistry()
            reg_429.register(MockFreesoundProvider(available=True, fail_429=True), priority=15)
            reg_429.register(ProceduralFallbackProvider(), priority=90)
            cue_pref = AudioCue(
                cue_id="hit-429",
                role="hit",
                start_sec=0.0,
                duration_sec=0.8,
                prompt="snap",
                preferred_provider="mock_freesound",
            )
            ctx2 = ProviderContext(out_dir=tmp / "out2", cache_dir=tmp / "cache", repo_root=tmp / "repo")
            res2 = reg_429.resolve_cue(cue_pref, ctx2)
            self.assertEqual(res2.provider, "procedural_fallback")
            self.assertTrue(any("mock_freesound:rate_limited" in fb for fb in ctx2.fallbacks_triggered))


if __name__ == "__main__":
    unittest.main()
