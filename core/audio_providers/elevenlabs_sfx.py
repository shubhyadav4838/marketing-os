"""ElevenLabs Sound Effects v3 provider with namespaced cache and credit budget."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from core import elevenlabs_audio
from core.audio_providers.base import ProviderError
from core.audio_providers.cache import AudioCache
from core.audio_providers.models import AudioCue, AudioStemResult, ProviderContext, VALID_AUDIO_ROLES


class ElevenLabsSFXProvider:
    """Active cloud sound-design provider via POST /v1/sound-generation (SFX v3)."""

    name = "elevenlabs_sfx"
    supported_roles = VALID_AUDIO_ROLES

    def __init__(
        self,
        *,
        client: Any | None = None,
        model_id: str = elevenlabs_audio.DEFAULT_SFX_MODEL,
        output_format: str = "mp3_44100_128",
        allow_paid_formats: bool = False,
        timeout_sec: float = 30.0,
    ) -> None:
        self._client = client
        self.model_id = model_id
        self.output_format = output_format
        self.allow_paid_formats = allow_paid_formats
        self.timeout_sec = timeout_sec

    def is_available(self, ctx: ProviderContext) -> tuple[bool, str | None]:
        if ctx.offline:
            return False, "offline_mode"
        if self._client is None and not os.environ.get("ELEVENLABS_API_KEY", "").strip():
            return False, "ELEVENLABS_API_KEY not set"
        return True, None

    @staticmethod
    def effective_stem_duration(cue: AudioCue) -> float:
        if cue.stem_duration_sec is not None:
            return min(30.0, max(0.5, float(cue.stem_duration_sec)))
        if cue.loop:
            return min(10.0, max(0.5, float(cue.duration_sec)))
        return min(30.0, max(0.5, float(cue.duration_sec)))

    def estimate_credits(self, cue: AudioCue) -> int:
        return elevenlabs_audio.estimate_sfx_credits(self.effective_stem_duration(cue))

    @staticmethod
    def _ext_for_format(output_format: str) -> str:
        low = (output_format or "").lower()
        if low.startswith("mp3"):
            return "mp3"
        if low.startswith("opus"):
            return "opus"
        if low.startswith("wav") or low.startswith("pcm"):
            return "wav"
        return "mp3"

    def resolve(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        if not cue.prompt.strip():
            raise ProviderError(self.name, "empty_prompt", f"Cue '{cue.cue_id}' has no prompt")

        stem_dur = self.effective_stem_duration(cue)
        ext = self._ext_for_format(self.output_format)
        cache = AudioCache(ctx.cache_dir)
        cache_key = cache.compute_key(
            provider=self.name,
            model_id=self.model_id,
            output_format=self.output_format,
            prompt=cue.prompt,
            stem_duration_sec=stem_dur,
            loop=cue.loop,
            prompt_influence=cue.prompt_influence,
        )

        # Cache lookup ALWAYS runs before budget check or network call.
        cached = cache.get(self.name, cache_key)
        if cached is not None:
            cached_path, cached_meta = cached
            return AudioStemResult(
                cue_id=cue.cue_id,
                role=cue.role,
                provider=self.name,
                file_path=cached_path.as_posix(),
                duration_sec=cached_meta.get("duration_seconds", stem_dur),
                cache_hit=True,
                cache_key=cache_key,
                estimated_credits=0,
                actual_credits=0,
                metadata={"model_id": self.model_id, "output_format": self.output_format},
            )

        est_credits = elevenlabs_audio.estimate_sfx_credits(stem_dur)
        if ctx.credit_budget_ceiling > 0 and (ctx.credits_spent + est_credits) > ctx.credit_budget_ceiling:
            raise ProviderError(
                self.name,
                "budget_exceeded",
                (
                    f"Run credit ceiling {ctx.credit_budget_ceiling} would be exceeded "
                    f"(spent={ctx.credits_spent}, needed={est_credits})"
                ),
            )

        if ctx.dry_run:
            ctx.credits_spent += est_credits
            return AudioStemResult(
                cue_id=cue.cue_id,
                role=cue.role,
                provider=self.name,
                file_path="",
                duration_sec=stem_dur,
                cache_hit=False,
                cache_key=cache_key,
                estimated_credits=est_credits,
                actual_credits=None,
                metadata={"dry_run": True, "model_id": self.model_id, "output_format": self.output_format},
            )

        tmp_dir = ctx.out_dir / "_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"{cue.cue_id}.{cache_key[:12]}.{ext}"
        try:
            gen = elevenlabs_audio.generate_sfx(
                cue.prompt,
                tmp_path,
                duration_seconds=stem_dur,
                prompt_influence=cue.prompt_influence,
                loop=cue.loop,
                model_id=self.model_id,
                output_format=self.output_format,
                allow_paid_formats=self.allow_paid_formats,
                timeout_sec=self.timeout_sec,
                retry_delay_sec=ctx.retry_delay_sec,
                client=self._client,
            )
            cached_path = cache.put(
                self.name,
                cache_key,
                tmp_path,
                ext,
                {
                    "model_id": gen.get("model_id", self.model_id),
                    "output_format": gen.get("output_format", self.output_format),
                    "duration_seconds": stem_dur,
                    "loop": cue.loop,
                    "prompt_influence": cue.prompt_influence,
                    "estimated_credits": gen.get("estimated_credits", est_credits),
                    "actual_credits": gen.get("actual_credits"),
                },
            )
        except elevenlabs_audio.ElevenLabsAPIError as exc:
            raise ProviderError(
                self.name,
                exc.reason_code,
                str(exc),
                retryable=exc.retryable,
                status_code=exc.status_code,
            ) from exc
        except (ValueError, RuntimeError) as exc:
            raise ProviderError(self.name, "invalid_request", str(exc)) from exc
        finally:
            tmp_path.unlink(missing_ok=True)

        actual = gen.get("actual_credits")
        spent_delta = int(actual) if actual is not None else int(gen.get("estimated_credits", est_credits))
        ctx.credits_spent += spent_delta

        return AudioStemResult(
            cue_id=cue.cue_id,
            role=cue.role,
            provider=self.name,
            file_path=cached_path.as_posix(),
            duration_sec=stem_dur,
            cache_hit=False,
            cache_key=cache_key,
            estimated_credits=int(gen.get("estimated_credits", est_credits)),
            actual_credits=actual,
            metadata={"model_id": self.model_id, "output_format": self.output_format},
        )
