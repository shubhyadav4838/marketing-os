"""ElevenLabs audio wrapper and CLI for the Marketing OS audio-sfx agent.

Loads .env into the process environment so ELEVENLABS_API_KEY is available
automatically without ever embedding secrets in code. SDK imports are lazy
so offline helpers, tests, and fallbacks work even without the SDK installed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Iterable

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(REPO_ROOT / ".env")

DEFAULT_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # George (pre-made, works on free plans)
DEFAULT_TTS_MODEL = "eleven_v4"
DEFAULT_SFX_MODEL = "eleven_text_to_sound_v3"
DEFAULT_MUSIC_MODEL = "music_v2_5"
DEFAULT_STT_MODEL = "scribe_v3"

FREE_TIER_DISALLOWED_FORMAT_PREFIXES: tuple[str, ...] = ("pcm_", "wav_")
FREE_TIER_DISALLOWED_FORMATS: frozenset[str] = frozenset({"mp3_44100_192"})


class ElevenLabsAPIError(RuntimeError):
    """Typed error raised on ElevenLabs API, transport, or free-tier guardrail failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        reason_code: str = "api_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.reason_code = reason_code
        self.retryable = retryable


def estimate_sfx_credits(duration_seconds: float | None) -> int:
    """Estimate ElevenLabs SFX credits deterministically (40 credits/sec; 200 auto)."""
    if duration_seconds is None:
        return 200
    return max(1, math.ceil(float(duration_seconds) * 40.0))


def _validate_output_format(output_format: str, *, allow_paid_formats: bool = False) -> None:
    fmt = (output_format or "").strip().lower()
    if not fmt:
        raise ValueError("output_format cannot be empty")
    env_allow = os.environ.get("ELEVENLABS_ALLOW_PAID_FORMATS", "").strip().lower() == "true"
    if allow_paid_formats or env_allow:
        return
    if fmt in FREE_TIER_DISALLOWED_FORMATS or fmt.startswith(FREE_TIER_DISALLOWED_FORMAT_PREFIXES):
        raise ValueError(
            f"output_format '{output_format}' requires a paid ElevenLabs tier. "
            "Use 'mp3_44100_128' on free tier or set ELEVENLABS_ALLOW_PAID_FORMATS=true."
        )


def _extract_credit_cost(headers: Any) -> int | None:
    if headers is None:
        return None
    items: Iterable[tuple[Any, Any]]
    if hasattr(headers, "items"):
        items = headers.items()
    else:
        return None
    lowered = {str(k).lower(): v for k, v in items}
    for key in ("character-cost", "x-character-count"):
        raw = lowered.get(key)
        if raw is None:
            continue
        try:
            value = int(float(str(raw).strip()))
            if value >= 0:
                return value
        except (TypeError, ValueError):
            continue
    return None


def _classify_api_error(exc: Exception) -> ElevenLabsAPIError:
    if isinstance(exc, ElevenLabsAPIError):
        return exc

    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        mapping: dict[int, tuple[str, bool]] = {
            401: ("auth_error", False),
            402: ("paid_plan_required", False),
            422: ("invalid_params", False),
            429: ("rate_limited", False),
        }
        if status_code in mapping:
            reason, retryable = mapping[status_code]
        elif 500 <= status_code < 600:
            reason, retryable = ("server_error", True)
        else:
            reason, retryable = (f"http_{status_code}", False)
        return ElevenLabsAPIError(
            f"ElevenLabs API error ({status_code}/{reason}): {exc}",
            status_code=status_code,
            reason_code=reason,
            retryable=retryable,
        )

    if isinstance(exc, TimeoutError):
        return ElevenLabsAPIError(
            f"ElevenLabs request timed out: {exc}",
            reason_code="timeout",
            retryable=True,
        )

    try:
        import httpx

        if isinstance(exc, httpx.TimeoutException):
            return ElevenLabsAPIError(
                f"ElevenLabs request timed out: {exc}",
                reason_code="timeout",
                retryable=True,
            )
        if isinstance(exc, httpx.RequestError):
            return ElevenLabsAPIError(
                f"ElevenLabs network error: {exc}",
                reason_code="network_error",
                retryable=True,
            )
    except ImportError:
        pass

    return ElevenLabsAPIError(
        f"ElevenLabs unexpected error: {exc}",
        reason_code="api_error",
        retryable=False,
    )


def get_client() -> Any:
    """Create an ElevenLabs SDK client using ELEVENLABS_API_KEY from the environment."""
    if not os.environ.get("ELEVENLABS_API_KEY", "").strip():
        raise RuntimeError(
            "ELEVENLABS_API_KEY is not set. Run `npx -y @elevenlabs/cli@latest onboard init` "
            "or add it to .env."
        )
    from elevenlabs import ElevenLabs

    return ElevenLabs()


def _write_audio_stream(chunks: Iterable[bytes], output_path: Path) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    total_bytes = 0
    try:
        with tmp.open("wb") as handle:
            for chunk in chunks:
                if chunk:
                    handle.write(chunk)
                    total_bytes += len(chunk)
        if total_bytes == 0:
            raise ElevenLabsAPIError(
                f"ElevenLabs returned 0 bytes for {output_path}",
                reason_code="empty_audio",
                retryable=False,
            )
        os.replace(tmp, output_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return total_bytes


def generate_voiceover(
    text: str,
    output_path: Path,
    *,
    voice_id: str = DEFAULT_VOICE_ID,
    model_id: str = DEFAULT_TTS_MODEL,
    output_format: str = "mp3_44100_128",
    stability: float = 0.5,
    similarity_boost: float = 0.75,
    language_code: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Synthesize spoken voiceover audio via ElevenLabs Text-to-Speech."""
    if not text.strip():
        raise ValueError("Voiceover text cannot be empty")
    from elevenlabs import VoiceSettings

    sdk = client or get_client()
    kwargs: dict[str, Any] = {
        "text": text,
        "voice_id": voice_id,
        "model_id": model_id,
        "output_format": output_format,
        "voice_settings": VoiceSettings(
            stability=stability,
            similarity_boost=similarity_boost,
        ),
    }
    if language_code:
        kwargs["language_code"] = language_code
    audio = sdk.text_to_speech.convert(**kwargs)
    size_bytes = _write_audio_stream(audio, output_path)
    return {
        "output_path": output_path.as_posix(),
        "size_bytes": size_bytes,
        "voice_id": voice_id,
        "model_id": model_id,
        "output_format": output_format,
    }


def generate_sfx(
    prompt: str,
    output_path: Path,
    *,
    duration_seconds: float | None = None,
    prompt_influence: float = 0.3,
    loop: bool = False,
    model_id: str = DEFAULT_SFX_MODEL,
    output_format: str = "mp3_44100_128",
    allow_paid_formats: bool = False,
    timeout_sec: float = 30.0,
    max_retries: int = 1,
    retry_delay_sec: float = 1.0,
    client: Any | None = None,
) -> dict[str, Any]:
    """Generate a sound effect from a text description using SFX v3 guardrails."""
    if not prompt.strip():
        raise ValueError("SFX prompt cannot be empty")
    if duration_seconds is not None and not (0.5 <= duration_seconds <= 30.0):
        raise ValueError("duration_seconds must be between 0.5 and 30.0")
    if not (0.0 <= prompt_influence <= 1.0):
        raise ValueError("prompt_influence must be between 0.0 and 1.0")
    if model_id == "eleven_text_to_sound_v2":
        warnings.warn(
            "Model 'eleven_text_to_sound_v2' is deprecated; prefer 'eleven_text_to_sound_v3'.",
            DeprecationWarning,
            stacklevel=2,
        )
    _validate_output_format(output_format, allow_paid_formats=allow_paid_formats)

    sdk = client or get_client()
    kwargs: dict[str, Any] = {
        "text": prompt,
        "model_id": model_id,
        "prompt_influence": prompt_influence,
        "loop": loop,
        "output_format": output_format,
    }
    if duration_seconds is not None:
        kwargs["duration_seconds"] = duration_seconds

    sfx_api = sdk.text_to_sound_effects
    use_raw = hasattr(sfx_api, "with_raw_response") and hasattr(sfx_api.with_raw_response, "convert")
    request_options = {"timeout_in_seconds": timeout_sec}
    estimated_credits = estimate_sfx_credits(duration_seconds)

    attempts = max(0, int(max_retries)) + 1
    last_error: ElevenLabsAPIError | None = None
    size_bytes = 0
    actual_credits: int | None = None

    for attempt in range(attempts):
        try:
            if use_raw:
                raw_res = sfx_api.with_raw_response.convert(
                    **kwargs,
                    request_options=request_options,
                )
                if hasattr(raw_res, "__enter__"):
                    with raw_res as resp:
                        actual_credits = _extract_credit_cost(getattr(resp, "headers", None))
                        chunks = getattr(resp, "data", resp)
                        size_bytes = _write_audio_stream(chunks, output_path)
                else:
                    actual_credits = _extract_credit_cost(getattr(raw_res, "headers", None))
                    chunks = getattr(raw_res, "data", raw_res)
                    size_bytes = _write_audio_stream(chunks, output_path)
            else:
                try:
                    audio = sfx_api.convert(**kwargs, request_options=request_options)
                except TypeError:
                    audio = sfx_api.convert(**kwargs)
                size_bytes = _write_audio_stream(audio, output_path)
            last_error = None
            break
        except Exception as exc:
            classified = _classify_api_error(exc)
            last_error = classified
            if classified.retryable and attempt < attempts - 1:
                if retry_delay_sec > 0:
                    time.sleep(retry_delay_sec)
                continue
            raise classified from exc

    if last_error is not None:
        raise last_error

    return {
        "output_path": output_path.as_posix(),
        "size_bytes": size_bytes,
        "model_id": model_id,
        "duration_seconds": duration_seconds,
        "output_format": output_format,
        "loop": loop,
        "prompt_influence": prompt_influence,
        "estimated_credits": estimated_credits,
        "actual_credits": actual_credits,
    }


def generate_music(
    prompt: str,
    output_path: Path,
    *,
    music_length_ms: int = 30_000,
    force_instrumental: bool = True,
    model_id: str = DEFAULT_MUSIC_MODEL,
    output_format: str = "auto",
    allow_paid_music: bool = False,
    client: Any | None = None,
) -> dict[str, Any]:
    """Compose a background music bed from a text prompt (guarded on free tier)."""
    if not prompt.strip():
        raise ValueError("Music prompt cannot be empty")
    if not (3_000 <= music_length_ms <= 600_000):
        raise ValueError("music_length_ms must be between 3000 and 600000")
    env_allow = os.environ.get("ELEVENLABS_MUSIC_PAID", "").strip().lower() == "true"
    if not allow_paid_music and not env_allow:
        raise ElevenLabsAPIError(
            "ElevenLabs Music endpoint requires a paid plan (402). "
            "Set ELEVENLABS_MUSIC_PAID=true to enable.",
            status_code=402,
            reason_code="paid_plan_required",
            retryable=False,
        )

    sdk = client or get_client()
    audio = sdk.music.compose(
        prompt=prompt,
        music_length_ms=music_length_ms,
        model_id=model_id,
        force_instrumental=force_instrumental,
        output_format=output_format,
    )
    size_bytes = _write_audio_stream(audio, output_path)
    return {
        "output_path": output_path.as_posix(),
        "size_bytes": size_bytes,
        "model_id": model_id,
        "music_length_ms": music_length_ms,
        "force_instrumental": force_instrumental,
        "output_format": output_format,
    }


def transcribe_words(
    audio_path: Path,
    *,
    model_id: str = DEFAULT_STT_MODEL,
    language_code: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Extract word-level timestamps from an audio file via ElevenLabs Scribe."""
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    sdk = client or get_client()
    kwargs: dict[str, Any] = {
        "model_id": model_id,
        "timestamps_granularity": "word",
    }
    if language_code:
        kwargs["language_code"] = language_code
    with audio_path.open("rb") as audio_file:
        result = sdk.speech_to_text.convert(file=audio_file, **kwargs)

    words = [
        {
            "word": w.text,
            "start_sec": round(float(w.start), 3),
            "end_sec": round(float(w.end), 3),
        }
        for w in (getattr(result, "words", None) or [])
        if getattr(w, "type", "word") == "word" and w.start is not None and w.end is not None
    ]
    return {
        "audio_file": audio_path.as_posix(),
        "alignment_method": "elevenlabs_scribe",
        "model_id": model_id,
        "text": getattr(result, "text", ""),
        "language_code": getattr(result, "language_code", None),
        "words": words,
    }


def list_premade_voices(*, client: Any | None = None) -> list[dict[str, str]]:
    """List pre-made voices usable across free and paid plans."""
    sdk = client or get_client()
    response = sdk.voices.get_all()
    return [
        {"voice_id": v.voice_id, "name": v.name}
        for v in (getattr(response, "voices", None) or [])
        if getattr(v, "category", None) == "premade"
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ElevenLabs audio CLI for Marketing OS")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tts = sub.add_parser("tts", help="Generate voiceover audio")
    text_grp = p_tts.add_mutually_exclusive_group(required=True)
    text_grp.add_argument("--text", help="Spoken script text")
    text_grp.add_argument("--text-file", type=Path, help="UTF-8 file containing spoken script")
    p_tts.add_argument("--out", type=Path, required=True, help="Output audio path")
    p_tts.add_argument("--voice-id", default=DEFAULT_VOICE_ID)
    p_tts.add_argument("--model-id", default=DEFAULT_TTS_MODEL)
    p_tts.add_argument("--output-format", default="mp3_44100_128")
    p_tts.add_argument("--stability", type=float, default=0.5)
    p_tts.add_argument("--similarity-boost", type=float, default=0.75)
    p_tts.add_argument("--language-code", default=None)

    p_sfx = sub.add_parser("sfx", help="Generate sound effect audio")
    p_sfx.add_argument("--prompt", required=True, help="Sound effect description")
    p_sfx.add_argument("--out", type=Path, required=True, help="Output audio path")
    p_sfx.add_argument("--duration", type=float, default=None, help="Duration in seconds (0.5-30)")
    p_sfx.add_argument("--prompt-influence", type=float, default=0.3)
    p_sfx.add_argument("--loop", action="store_true")
    p_sfx.add_argument("--model-id", default=DEFAULT_SFX_MODEL)
    p_sfx.add_argument("--output-format", default="mp3_44100_128")
    p_sfx.add_argument("--allow-paid-formats", action="store_true")
    p_sfx.add_argument("--timeout", type=float, default=30.0)

    p_mus = sub.add_parser("music", help="Generate background music track (paid tier only)")
    p_mus.add_argument("--prompt", required=True, help="Music mood and instrumentation prompt")
    p_mus.add_argument("--out", type=Path, required=True, help="Output audio path")
    p_mus.add_argument("--duration-ms", type=int, default=30_000)
    p_mus.add_argument("--allow-vocals", action="store_true")
    p_mus.add_argument("--model-id", default=DEFAULT_MUSIC_MODEL)
    p_mus.add_argument("--output-format", default="auto")
    p_mus.add_argument("--allow-paid-music", action="store_true")

    p_stt = sub.add_parser("transcribe", help="Extract word-level timestamps via Scribe v3")
    p_stt.add_argument("--input", dest="audio_path", type=Path, required=True)
    p_stt.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    p_stt.add_argument("--model-id", default=DEFAULT_STT_MODEL)
    p_stt.add_argument("--language-code", default=None)

    sub.add_parser("voices", help="List pre-made ElevenLabs voices")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "tts":
            script = (
                args.text_file.read_text(encoding="utf-8-sig")
                if args.text_file is not None
                else args.text
            )
            result: Any = generate_voiceover(
                script,
                args.out,
                voice_id=args.voice_id,
                model_id=args.model_id,
                output_format=args.output_format,
                stability=args.stability,
                similarity_boost=args.similarity_boost,
                language_code=args.language_code,
            )
        elif args.command == "sfx":
            result = generate_sfx(
                args.prompt,
                args.out,
                duration_seconds=args.duration,
                prompt_influence=args.prompt_influence,
                loop=args.loop,
                model_id=args.model_id,
                output_format=args.output_format,
                allow_paid_formats=args.allow_paid_formats,
                timeout_sec=args.timeout,
            )
        elif args.command == "music":
            result = generate_music(
                args.prompt,
                args.out,
                music_length_ms=args.duration_ms,
                force_instrumental=not args.allow_vocals,
                model_id=args.model_id,
                output_format=args.output_format,
                allow_paid_music=args.allow_paid_music,
            )
        elif args.command == "transcribe":
            result = transcribe_words(
                args.audio_path,
                model_id=args.model_id,
                language_code=args.language_code,
            )
            if args.out is not None:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        else:
            result = {"voices": list_premade_voices()}
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
