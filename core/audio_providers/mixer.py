"""Deterministic dual-mode FFmpeg timeline mixer using -/filter_complex scripts."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.audio_providers.base import ProviderRegistry
from core.audio_providers.cache import default_cache_dir
from core.audio_providers.models import (
    AudioCue,
    AudioManifest,
    AudioStemResult,
    BeatMap,
    BeatMarker,
    ONSET_TRIM_ROLES,
    ProviderContext,
    cues_from_storyboard,
)
from core.media_qa import LOUDNORM_JSON_RE, _measure_edge_silence, _measure_loudness, _safe_float

SAMPLE_RATE = 48_000
CHANNELS = 2
TARGET_LUFS = -14.0
TARGET_TP = -1.2  # 0.2 dB headroom guarantees measured true peak stays <= -1.0 dBTP.
TARGET_LRA = 11.0
DEFAULT_CREDIT_BUDGET = 1500


def _require_bin(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Required binary '{name}' not found on PATH")
    return found


def _probe_audio(path: Path) -> dict[str, Any]:
    ffprobe_bin = _require_bin("ffprobe")
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"ffprobe failed on {path}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if a_stream is None:
        raise RuntimeError(f"No audio stream found in {path}")
    dur = _safe_float(fmt.get("duration")) or _safe_float(a_stream.get("duration")) or 0.0
    sr = int(a_stream["sample_rate"]) if a_stream.get("sample_rate") else None
    ch = int(a_stream["channels"]) if a_stream.get("channels") else None
    return {
        "sample_rate_hz": sr,
        "channels": ch,
        "duration_sec": round(dur, 3),
        "codec_name": a_stream.get("codec_name"),
    }


def _decode_stem_to_wav(src_path: Path, dst_path: Path, *, trim_onset: bool) -> float:
    ffmpeg_bin = _require_bin("ffmpeg")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_name(f".{dst_path.name}.{os.getpid()}.tmp.wav")

    def _run(use_trim: bool) -> None:
        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_path)]
        if use_trim:
            cmd += ["-af", "silenceremove=start_periods=1:start_threshold=-40dB:detection=peak"]
        cmd += ["-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-c:a", "pcm_s16le", str(tmp_path)]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg decode failed for {src_path}: {proc.stderr.strip()}")

    try:
        _run(trim_onset)
        dur = _probe_audio(tmp_path)["duration_sec"]
        if trim_onset and dur < 0.05:
            _run(False)
            dur = _probe_audio(tmp_path)["duration_sec"]
        os.replace(tmp_path, dst_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return float(dur)


def _apply_two_pass_loudnorm(src_wav: Path, dst_wav: Path) -> None:
    ffmpeg_bin = _require_bin("ffmpeg")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_wav.with_name(f".{dst_wav.name}.{os.getpid()}.tmp.wav")

    pass1 = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(src_wav),
            "-af",
            f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    matches = LOUDNORM_JSON_RE.findall(pass1.stderr)
    af_filter = f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}"
    if matches:
        try:
            stats = json.loads(matches[-1])
            vals = [
                _safe_float(stats.get("input_i")),
                _safe_float(stats.get("input_tp")),
                _safe_float(stats.get("input_lra")),
                _safe_float(stats.get("input_thresh")),
                _safe_float(stats.get("target_offset")),
            ]
            if all(v is not None for v in vals):
                af_filter = (
                    f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}"
                    f":measured_I={vals[0]}:measured_TP={vals[1]}:measured_LRA={vals[2]}"
                    f":measured_thresh={vals[3]}:offset={vals[4]}:linear=true"
                )
        except json.JSONDecodeError:
            pass

    try:
        pass2 = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(src_wav),
                "-af",
                af_filter,
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                str(CHANNELS),
                "-c:a",
                "pcm_s16le",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            check=False,
        )
        if pass2.returncode != 0:
            raise RuntimeError(f"ffmpeg loudnorm failed: {pass2.stderr.strip()}")
        os.replace(tmp_path, dst_wav)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _run_filtergraph(inputs: list[Path], script_path: Path, filter_lines: list[str], dst_wav: Path) -> None:
    ffmpeg_bin = _require_bin("ffmpeg")
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(";\n".join(filter_lines) + "\n", encoding="utf-8")

    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    for inp in inputs:
        cmd += ["-i", str(inp)]
    cmd += [
        "-/filter_complex",
        str(script_path),
        "-map",
        "[pre_master]",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-c:a",
        "pcm_s16le",
        str(dst_wav),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg mix failed (script {script_path.name}): {proc.stderr.strip()}")


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _build_bed_chain(
    input_idx: int,
    label_prefix: str,
    cue: AudioCue,
    measured_dur: float,
) -> tuple[list[str], str]:
    lines: list[str] = []
    dur = max(0.05, float(cue.duration_sec))
    base_label = f"[{label_prefix}_base]"
    lines.append(f"[{input_idx}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo{base_label}")

    current = base_label
    if cue.loop and measured_dur > 0.05 and measured_dur < dur - 0.05:
        cf = min(0.12, measured_dur * 0.25)
        step = max(0.05, measured_dur - cf)
        repeats = max(2, int(math.ceil((dur - cf) / step)) + 1)
        if repeats <= 12:
            split_labels = [f"[{label_prefix}_r{i}]" for i in range(repeats)]
            lines.append(f"{current}asplit={repeats}{''.join(split_labels)}")
            acc = split_labels[0]
            for idx in range(1, repeats):
                nxt = f"[{label_prefix}_cf{idx}]"
                lines.append(f"{acc}{split_labels[idx]}acrossfade=d={cf:.3f}:c1=tri:c2=tri{nxt}")
                acc = nxt
            current = acc
        else:
            loop_label = f"[{label_prefix}_lp]"
            lines.append(f"{current}aloop=loop={repeats - 1}:size={int(measured_dur * SAMPLE_RATE)}{loop_label}")
            current = loop_label

    fade_in = min(float(cue.fade_in_sec), 0.015)
    fade_out = min(float(cue.fade_out_sec), 0.30, dur * 0.4)
    fade_out_st = max(0.0, dur - fade_out)
    delay_ms = max(0, int(round(cue.start_sec * 1000.0)))
    out_label = f"[{label_prefix}_out]"

    chain = (
        f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d={fade_in:.3f},"
        f"afade=t=out:st={fade_out_st:.3f}:d={fade_out:.3f},"
        f"volume={cue.gain_db:.2f}dB"
    )
    if delay_ms > 0:
        chain += f",adelay={delay_ms}:all=1"
    lines.append(f"{current}{chain}{out_label}")
    return lines, out_label


def _build_sfx_chain(
    input_idx: int,
    label_prefix: str,
    cue: AudioCue,
) -> tuple[list[str], str]:
    dur = max(0.05, float(cue.duration_sec))
    fade_in = min(float(cue.fade_in_sec), 0.02, dur * 0.25)
    fade_out = min(float(cue.fade_out_sec), 0.15, dur * 0.4)
    fade_out_st = max(0.0, dur - fade_out)
    delay_ms = max(0, int(round(cue.start_sec * 1000.0)))
    out_label = f"[{label_prefix}_out]"

    chain = (
        f"[{input_idx}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS"
    )
    if fade_in > 0.0:
        chain += f",afade=t=in:st=0:d={fade_in:.3f}"
    if fade_out > 0.0:
        chain += f",afade=t=out:st={fade_out_st:.3f}:d={fade_out:.3f}"
    chain += f",volume={cue.gain_db:.2f}dB"
    if delay_ms > 0:
        chain += f",adelay={delay_ms}:all=1"
    return [f"{chain}{out_label}"], out_label


def _resolve_credit_budget(explicit: int | None) -> int:
    if explicit is not None:
        return int(explicit)
    raw = os.environ.get("ELEVENLABS_SFX_RUN_CREDIT_LIMIT", "").strip()
    if raw:
        try:
            return int(raw)
        except ValueError:
            pass
    return DEFAULT_CREDIT_BUDGET


def render_audio_timeline(
    storyboard_path: Path,
    out_dir: Path,
    *,
    client: str | None = None,
    vo_path: Path | None = None,
    registry: ProviderRegistry | None = None,
    cache_dir: Path | None = None,
    credit_budget: int | None = None,
    offline: bool = False,
    dry_run: bool = False,
    export_sfx_only: bool = False,
) -> dict[str, Any]:
    """Resolve all storyboard audio cues and render master_mix.wav + beat_map + manifest."""
    from core.audio_providers import build_default_registry

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8-sig"))
    run_id = str(storyboard.get("run_id") or out_dir.parent.name or "run")
    audio_mode, cues, total_duration_sec = cues_from_storyboard(storyboard)
    if vo_path is not None:
        audio_mode = "narrated"

    active_registry = registry if registry is not None else build_default_registry()
    budget = _resolve_credit_budget(credit_budget)
    ctx = ProviderContext(
        out_dir=out_dir,
        cache_dir=Path(cache_dir) if cache_dir is not None else default_cache_dir(),
        client=client,
        offline=offline,
        dry_run=dry_run,
        credit_budget_ceiling=budget,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    resolved: list[tuple[AudioCue, AudioStemResult]] = []
    for cue in cues:
        stem = active_registry.resolve_cue(cue, ctx)
        resolved.append((cue, stem))

    if dry_run:
        summary = {
            "run_id": run_id,
            "dry_run": True,
            "audio_mode": audio_mode,
            "total_duration_sec": total_duration_sec,
            "cue_count": len(resolved),
            "providers_used": ctx.providers_used,
            "cache_hits": ctx.cache_hits,
            "cache_misses": ctx.cache_misses,
            "estimated_credits": ctx.estimated_credits,
            "credit_budget_ceiling": budget,
            "fallbacks_triggered": ctx.fallbacks_triggered,
            "cues": [
                {
                    "cue_id": cue.cue_id,
                    "role": cue.role,
                    "start_sec": cue.start_sec,
                    "provider": stem.provider,
                    "cache_hit": stem.cache_hit,
                    "estimated_credits": stem.estimated_credits,
                }
                for cue, stem in resolved
            ],
        }
        _write_json_atomic(out_dir / "audio_dry_run.json", summary)
        return summary

    if total_duration_sec <= 0.0:
        raise ValueError("Storyboard total_duration_sec must be > 0")

    # Decode every stem to 48 kHz stereo PCM16 WAV (eliminates MP3-in-.wav bugs).
    stems_dir = out_dir / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)
    bed_items: list[tuple[AudioCue, Path, float]] = []
    sfx_items: list[tuple[AudioCue, Path, float]] = []

    for idx, (cue, stem) in enumerate(resolved):
        src = Path(stem.file_path)
        dst = stems_dir / f"{idx:02d}_{cue.cue_id}.wav"
        trim_onset = (
            cue.trim_leading_silence
            if cue.trim_leading_silence is not None
            else (cue.role in ONSET_TRIM_ROLES)
        )
        measured_dur = _decode_stem_to_wav(src, dst, trim_onset=trim_onset)
        if cue.role == "bed":
            bed_items.append((cue, dst, measured_dur))
        else:
            sfx_items.append((cue, dst, measured_dur))

    decoded_vo: Path | None = None
    if vo_path is not None:
        if not vo_path.is_file():
            raise FileNotFoundError(f"Voiceover file not found: {vo_path}")
        decoded_vo = stems_dir / "vo_48k.wav"
        _decode_stem_to_wav(vo_path, decoded_vo, trim_onset=False)

    # Assemble master FFmpeg filter_complex_script.
    inputs: list[Path] = []
    filter_lines: list[str] = []
    bed_labels: list[str] = []
    sfx_labels: list[str] = []

    for idx, (cue, wav_path, measured_dur) in enumerate(bed_items):
        in_idx = len(inputs)
        inputs.append(wav_path)
        lines, out_label = _build_bed_chain(in_idx, f"bed{idx}", cue, measured_dur)
        filter_lines.extend(lines)
        bed_labels.append(out_label)

    for idx, (cue, wav_path, _measured_dur) in enumerate(sfx_items):
        in_idx = len(inputs)
        inputs.append(wav_path)
        lines, out_label = _build_sfx_chain(in_idx, f"sfx{idx}", cue)
        filter_lines.extend(lines)
        sfx_labels.append(out_label)

    vo_in_idx: int | None = None
    if decoded_vo is not None:
        vo_in_idx = len(inputs)
        inputs.append(decoded_vo)

    if bed_labels:
        if len(bed_labels) == 1:
            filter_lines.append(f"{bed_labels[0]}anull[bed_bus]")
        else:
            filter_lines.append(
                f"{''.join(bed_labels)}amix=inputs={len(bed_labels)}:duration=longest:dropout_transition=0:normalize=0[bed_bus]"
            )

    if sfx_labels:
        if len(sfx_labels) == 1:
            filter_lines.append(f"{sfx_labels[0]}anull[sfx_bus]")
        else:
            filter_lines.append(
                f"{''.join(sfx_labels)}amix=inputs={len(sfx_labels)}:duration=longest:dropout_transition=0:normalize=0[sfx_bus]"
            )

    sum_inputs: list[str] = []
    if vo_in_idx is not None:
        filter_lines.append(
            f"[{vo_in_idx}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=0:{total_duration_sec:.3f},asetpts=PTS-STARTPTS[vo_raw]"
        )
        if bed_labels:
            filter_lines.append("[vo_raw]asplit=2[vo_a][vo_sc]")
            filter_lines.append("[bed_bus]equalizer=f=1750:t=h:w=1500:g=-4.5[bed_eq]")
            filter_lines.append(
                "[bed_eq][vo_sc]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=250:makeup=1,"
                "volume=-6.0dB[bed_ducked]"
            )
            sum_inputs.extend(["[vo_a]", "[bed_ducked]"])
        else:
            sum_inputs.append("[vo_raw]")
        if sfx_labels:
            sum_inputs.append("[sfx_bus]")
    else:
        if bed_labels:
            sum_inputs.append("[bed_bus]")
        if sfx_labels:
            sum_inputs.append("[sfx_bus]")

    if not sum_inputs:
        raise ValueError("Storyboard yielded no audio cues and no voiceover to mix")

    if len(sum_inputs) == 1:
        filter_lines.append(
            f"{sum_inputs[0]}apad=whole_dur={total_duration_sec:.3f},atrim=0:{total_duration_sec:.3f},"
            f"aresample={SAMPLE_RATE},aformat=sample_fmts=s16:channel_layouts=stereo[pre_master]"
        )
    else:
        filter_lines.append(
            f"{''.join(sum_inputs)}amix=inputs={len(sum_inputs)}:duration=longest:dropout_transition=0:normalize=0,"
            f"apad=whole_dur={total_duration_sec:.3f},atrim=0:{total_duration_sec:.3f},"
            f"aresample={SAMPLE_RATE},aformat=sample_fmts=s16:channel_layouts=stereo[pre_master]"
        )

    pre_master_wav = out_dir / "_pre_master.wav"
    master_mix_wav = out_dir / "master_mix.wav"
    try:
        _run_filtergraph(inputs, out_dir / "mix_filtergraph.txt", filter_lines, pre_master_wav)
        _apply_two_pass_loudnorm(pre_master_wav, master_mix_wav)
    finally:
        pre_master_wav.unlink(missing_ok=True)

    # Optional Add-On B: export -14 LUFS SFX-only companion stem (no bed, no VO).
    sfx_only_path_str: str | None = None
    if export_sfx_only and sfx_items:
        sfx_inputs: list[Path] = []
        sfx_lines: list[str] = []
        sfx_out_labels: list[str] = []
        for idx, (cue, wav_path, _dur) in enumerate(sfx_items):
            sfx_inputs.append(wav_path)
            lines, out_label = _build_sfx_chain(idx, f"sfxonly{idx}", cue)
            sfx_lines.extend(lines)
            sfx_out_labels.append(out_label)
        if len(sfx_out_labels) == 1:
            sfx_lines.append(
                f"{sfx_out_labels[0]}apad=whole_dur={total_duration_sec:.3f},atrim=0:{total_duration_sec:.3f},"
                f"aresample={SAMPLE_RATE},aformat=sample_fmts=s16:channel_layouts=stereo[pre_master]"
            )
        else:
            sfx_lines.append(
                f"{''.join(sfx_out_labels)}amix=inputs={len(sfx_out_labels)}:duration=longest:"
                f"dropout_transition=0:normalize=0,apad=whole_dur={total_duration_sec:.3f},"
                f"atrim=0:{total_duration_sec:.3f},aresample={SAMPLE_RATE},"
                f"aformat=sample_fmts=s16:channel_layouts=stereo[pre_master]"
            )
        pre_sfx_wav = out_dir / "_pre_sfx_only.wav"
        sfx_only_wav = out_dir / "sfx_only.wav"
        try:
            _run_filtergraph(sfx_inputs, out_dir / "sfx_only_filtergraph.txt", sfx_lines, pre_sfx_wav)
            _apply_two_pass_loudnorm(pre_sfx_wav, sfx_only_wav)
        finally:
            pre_sfx_wav.unlink(missing_ok=True)
        sfx_only_path_str = sfx_only_wav.as_posix()

    # Deterministic QA measurements via ffprobe + core.media_qa.
    probe = _probe_audio(master_mix_wav)
    lufs, tp, lufs_err = _measure_loudness(master_mix_wav)
    lead_sil, trail_sil, sil_err = _measure_edge_silence(master_mix_wav, probe["duration_sec"])
    if lufs_err:
        ctx.fallbacks_triggered.append(f"loudness_measure_warn:{lufs_err}")
    if sil_err:
        ctx.fallbacks_triggered.append(f"silence_measure_warn:{sil_err}")

    measured_specs = {
        "sample_rate_hz": probe["sample_rate_hz"],
        "channels": probe["channels"],
        "duration_sec": probe["duration_sec"],
        "integrated_lufs": lufs,
        "true_peak_dbtp": tp,
        "leading_silence_sec": lead_sil,
        "trailing_silence_sec": trail_sil,
    }

    # Build and write 04-audio/beat_map.json.
    raw_bm = storyboard.get("beat_map") if isinstance(storyboard.get("beat_map"), dict) else {}
    markers: list[BeatMarker] = []
    for cue, _stem in resolved:
        markers.append(
            BeatMarker(
                time_sec=round(float(cue.start_sec), 3),
                cue_id=cue.cue_id,
                role=cue.role,
                shot_id=cue.shot_id,
                label=cue.prompt[:60] if cue.prompt else cue.role,
            )
        )
    markers.sort(key=lambda m: (m.time_sec, m.cue_id))
    beat_map = BeatMap(
        run_id=run_id,
        audio_mode=audio_mode,
        total_duration_sec=probe["duration_sec"],
        bpm=_safe_float(raw_bm.get("bpm")) if raw_bm else None,
        markers=markers,
    )
    beat_map_path = out_dir / "beat_map.json"
    _write_json_atomic(beat_map_path, beat_map.model_dump())

    # Preserve existing word-level timestamps.json from Scribe/Whisper if present.
    timestamps_path = out_dir / "timestamps.json"
    if not timestamps_path.is_file():
        shot_timings = [
            {
                "shot_id": s.get("shot_id"),
                "actual_start_sec": s.get("start_sec"),
                "actual_end_sec": s.get("end_sec"),
            }
            for s in (storyboard.get("shots") or [])
            if isinstance(s, dict) and s.get("shot_id")
        ]
        _write_json_atomic(
            timestamps_path,
            {
                "run_id": run_id,
                "audio_file": master_mix_wav.as_posix(),
                "beat_map_file": beat_map_path.as_posix(),
                "total_duration_sec": probe["duration_sec"],
                "alignment_method": "beat_map_only" if audio_mode == "score_only_kinetic" else "none",
                "words": [],
                "shot_timings": shot_timings,
            },
        )

    confidence = "high"
    if any(fb.startswith("procedural_fallback:") for fb in ctx.fallbacks_triggered):
        confidence = "medium"

    artifacts: dict[str, Any] = {
        "master_mix": master_mix_wav.as_posix(),
        "beat_map": beat_map_path.as_posix(),
        "timestamps": timestamps_path.as_posix(),
        "voiceover_stem": vo_path.as_posix() if vo_path is not None else None,
    }
    if sfx_only_path_str is not None:
        artifacts["sfx_only_stem"] = sfx_only_path_str

    manifest = AudioManifest(
        run_id=run_id,
        stage="audio-sfx",
        tools_used=list(ctx.providers_used) + ["ffmpeg", "ffprobe"],
        fallbacks_triggered=ctx.fallbacks_triggered,
        confidence=confidence,
        audio_mode=audio_mode,
        providers_used=ctx.providers_used,
        cache_hits=ctx.cache_hits,
        cache_misses=ctx.cache_misses,
        estimated_credits=ctx.estimated_credits,
        actual_credits=ctx.actual_credits,
        credit_budget_ceiling=budget,
        measured_specs=measured_specs,
        artifacts=artifacts,
        cues=[
            {
                "cue_id": cue.cue_id,
                "role": cue.role,
                "start_sec": cue.start_sec,
                "duration_sec": cue.duration_sec,
                "shot_id": cue.shot_id,
                "provider": stem.provider,
                "file_path": stem.file_path,
                "cache_hit": stem.cache_hit,
                "cache_key": stem.cache_key,
                "estimated_credits": stem.estimated_credits,
                "actual_credits": stem.actual_credits,
                "fallback_reason": stem.fallback_reason,
            }
            for cue, stem in resolved
        ],
    )
    manifest_payload = manifest.model_dump()
    _write_json_atomic(out_dir / "audio_manifest.json", manifest_payload)
    return manifest_payload
