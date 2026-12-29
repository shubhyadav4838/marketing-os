"""Deterministic media QA CLI for verifying image manifests and rendered MP4s."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

REPO_ROOT = Path(__file__).resolve().parent.parent
MIN_IMAGE_BYTES_DEFAULT = 10_240
LOUDNORM_JSON_RE = re.compile(r'\{[^{}]*"input_i"[^{}]*\}', re.DOTALL)
SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")


def _resolve_asset_path(raw_path: str, manifest_dir: Path) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    repo_candidate = REPO_ROOT / candidate
    if repo_candidate.exists():
        return repo_candidate
    return manifest_dir / candidate


def check_images(manifest_path: Path, min_bytes: int = MIN_IMAGE_BYTES_DEFAULT) -> dict[str, Any]:
    """Validate every image listed in a visual_manifest.json file."""
    if not manifest_path.is_file():
        return {
            "manifest": manifest_path.as_posix(),
            "passed": False,
            "error": f"Manifest not found: {manifest_path}",
            "total_checked": 0,
            "failed_count": 1,
            "assets": [],
        }

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        return {
            "manifest": manifest_path.as_posix(),
            "passed": False,
            "error": f"Invalid manifest JSON: {exc}",
            "total_checked": 0,
            "failed_count": 1,
            "assets": [],
        }

    raw_assets = payload.get("assets", []) if isinstance(payload, dict) else payload
    if not isinstance(raw_assets, list) or not raw_assets:
        return {
            "manifest": manifest_path.as_posix(),
            "passed": False,
            "error": "Manifest contains no assets",
            "total_checked": 0,
            "failed_count": 1,
            "assets": [],
        }

    results: list[dict[str, Any]] = []
    failed = 0
    for idx, item in enumerate(raw_assets):
        if isinstance(item, str):
            asset_id = f"asset-{idx + 1:02d}"
            file_path_str = item
        elif isinstance(item, dict) and item.get("file_path"):
            asset_id = str(item.get("asset_id") or f"asset-{idx + 1:02d}")
            file_path_str = str(item["file_path"])
        else:
            failed += 1
            results.append(
                {
                    "asset_id": f"asset-{idx + 1:02d}",
                    "file_path": None,
                    "exists": False,
                    "size_bytes": 0,
                    "size_ok": False,
                    "width": None,
                    "height": None,
                    "has_alpha": None,
                    "passed": False,
                    "error": "Missing file_path entry in manifest",
                }
            )
            continue

        resolved = _resolve_asset_path(file_path_str, manifest_path.parent)
        entry: dict[str, Any] = {
            "asset_id": asset_id,
            "file_path": file_path_str.replace("\\", "/"),
            "exists": resolved.is_file(),
            "size_bytes": 0,
            "size_ok": False,
            "width": None,
            "height": None,
            "has_alpha": None,
            "passed": False,
            "error": None,
        }
        if not entry["exists"]:
            entry["error"] = f"File not found: {resolved}"
            failed += 1
            results.append(entry)
            continue

        size_bytes = resolved.stat().st_size
        entry["size_bytes"] = size_bytes
        entry["size_ok"] = size_bytes > min_bytes

        try:
            with Image.open(resolved) as img:
                img.load()
                width, height = img.size
                entry["width"] = width
                entry["height"] = height
                entry["has_alpha"] = "A" in img.getbands()
        except (UnidentifiedImageError, OSError) as exc:
            entry["error"] = f"Unreadable image: {exc}"
            failed += 1
            results.append(entry)
            continue

        if not entry["size_ok"]:
            entry["error"] = f"File size {size_bytes} bytes is not > {min_bytes} bytes"
            failed += 1
        elif not entry["width"] or not entry["height"]:
            entry["error"] = "Invalid image dimensions"
            failed += 1
        else:
            entry["passed"] = True

        results.append(entry)

    return {
        "manifest": manifest_path.as_posix(),
        "passed": failed == 0,
        "total_checked": len(results),
        "failed_count": failed,
        "assets": results,
    }


def _parse_fps(rate: str | None) -> float | None:
    if not rate or rate in ("0/0", "N/A"):
        return None
    try:
        value = float(Fraction(rate))
        return round(value, 2) if value > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)
        if parsed != parsed or parsed in (float("inf"), float("-inf")):
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def _measure_loudness(mp4_path: Path) -> tuple[float | None, float | None, str | None]:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None, None, "ffmpeg not found on PATH"
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(mp4_path),
            "-af",
            "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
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
    matches = LOUDNORM_JSON_RE.findall(proc.stderr)
    if not matches:
        return None, None, f"ffmpeg loudnorm produced no JSON (exit {proc.returncode})"
    try:
        data = json.loads(matches[-1])
    except json.JSONDecodeError as exc:
        return None, None, f"Failed to parse loudnorm JSON: {exc}"
    lufs = _safe_float(data.get("input_i"))
    tp = _safe_float(data.get("input_tp"))
    return (round(lufs, 2) if lufs is not None else None), (round(tp, 2) if tp is not None else None), None


def _measure_edge_silence(
    mp4_path: Path, duration_sec: float | None
) -> tuple[float | None, float | None, str | None]:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None, None, "ffmpeg not found on PATH"
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(mp4_path),
            "-af",
            "silencedetect=noise=-45dB:d=0.5",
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
    if proc.returncode != 0:
        return None, None, f"ffmpeg silencedetect failed (exit {proc.returncode})"

    leading = 0.0
    trailing = 0.0
    current_start: float | None = None
    for line in proc.stderr.splitlines():
        m_start = SILENCE_START_RE.search(line)
        if m_start:
            current_start = float(m_start.group(1))
            continue
        m_end = SILENCE_END_RE.search(line)
        if m_end:
            end_t = float(m_end.group(1))
            dur = float(m_end.group(2))
            if current_start is not None and current_start <= 0.05:
                leading = max(leading, dur)
            if duration_sec is not None and abs(duration_sec - end_t) <= 0.15:
                trailing = max(trailing, dur)
            current_start = None

    if current_start is not None and duration_sec is not None:
        tail_dur = max(0.0, duration_sec - current_start)
        if current_start <= 0.05:
            leading = max(leading, tail_dur)
        trailing = max(trailing, tail_dur)

    return round(leading, 2), round(trailing, 2), None


def _empty_video_report(mp4_path: Path, error: str) -> dict[str, Any]:
    return {
        "file": mp4_path.as_posix(),
        "width": None,
        "height": None,
        "fps": None,
        "video_codec": None,
        "pixel_format": None,
        "audio_codec": None,
        "duration_sec": None,
        "audio_lufs": None,
        "true_peak_dbtp": None,
        "leading_silence_sec": None,
        "trailing_silence_sec": None,
        "file_size_mb": None,
        "passed": False,
        "issues": [error],
        "checks": {},
    }


def check_video(
    mp4_path: Path,
    *,
    target_duration: float | None = None,
    target_width: int = 1080,
    target_height: int = 1920,
    target_fps: float = 30.0,
    target_video_codec: str = "h264",
    target_pixel_format: str = "yuv420p",
    lufs_target: float = -14.0,
    lufs_tol: float = 2.5,
    duration_tol: float = 1.5,
    max_edge_silence: float = 1.5,
) -> dict[str, Any]:
    """Probe an MP4 with ffprobe and ffmpeg without fabricating missing values."""
    if not mp4_path.is_file():
        return _empty_video_report(mp4_path, f"Video file not found: {mp4_path}")

    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return _empty_video_report(mp4_path, "ffprobe not found on PATH")

    probe = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    if probe.returncode != 0 or not probe.stdout.strip():
        return _empty_video_report(
            mp4_path,
            f"ffprobe failed (exit {probe.returncode}): {probe.stderr.strip() or 'no output'}",
        )

    try:
        data = json.loads(probe.stdout)
    except json.JSONDecodeError as exc:
        return _empty_video_report(mp4_path, f"Invalid ffprobe JSON: {exc}")

    streams = data.get("streams", [])
    fmt = data.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v_stream["width"]) if v_stream and v_stream.get("width") else None
    height = int(v_stream["height"]) if v_stream and v_stream.get("height") else None
    fps = (
        _parse_fps(v_stream.get("avg_frame_rate")) or _parse_fps(v_stream.get("r_frame_rate"))
        if v_stream
        else None
    )
    video_codec = v_stream.get("codec_name") if v_stream else None
    pixel_format = v_stream.get("pix_fmt") if v_stream else None
    audio_codec = a_stream.get("codec_name") if a_stream else None

    raw_dur = _safe_float(fmt.get("duration")) or (
        _safe_float(v_stream.get("duration")) if v_stream else None
    )
    duration_sec = round(raw_dur, 2) if raw_dur is not None else None
    file_size_mb = round(mp4_path.stat().st_size / (1024 * 1024), 2)

    audio_lufs: float | None = None
    true_peak_dbtp: float | None = None
    leading_silence: float | None = None
    trailing_silence: float | None = None
    issues: list[str] = []

    if a_stream is not None:
        audio_lufs, true_peak_dbtp, lufs_err = _measure_loudness(mp4_path)
        if lufs_err:
            issues.append(lufs_err)
        leading_silence, trailing_silence, sil_err = _measure_edge_silence(mp4_path, duration_sec)
        if sil_err:
            issues.append(sil_err)

    if target_duration is not None:
        duration_ok = duration_sec is not None and abs(duration_sec - target_duration) <= duration_tol
    else:
        duration_ok = duration_sec is not None and duration_sec > 0

    checks = {
        "dimensions_ok": width == target_width and height == target_height,
        "fps_ok": fps is not None and abs(fps - target_fps) <= 0.5,
        "video_codec_ok": video_codec == target_video_codec,
        "pixel_format_ok": pixel_format == target_pixel_format,
        "audio_present": audio_codec is not None,
        "duration_ok": duration_ok,
        "loudness_ok": audio_lufs is not None and abs(audio_lufs - lufs_target) <= lufs_tol,
        "edge_silence_ok": (
            leading_silence is not None
            and trailing_silence is not None
            and leading_silence <= max_edge_silence
            and trailing_silence <= max_edge_silence
        ),
    }

    if not checks["dimensions_ok"]:
        issues.append(f"Dimensions {width}x{height} != required {target_width}x{target_height}")
    if not checks["fps_ok"]:
        issues.append(f"FPS {fps} outside required {target_fps} +/- 0.5")
    if not checks["video_codec_ok"]:
        issues.append(f"Video codec '{video_codec}' != '{target_video_codec}'")
    if not checks["pixel_format_ok"]:
        issues.append(f"Pixel format '{pixel_format}' != '{target_pixel_format}'")
    if not checks["audio_present"]:
        issues.append("No audio stream detected")
    if not checks["duration_ok"]:
        if target_duration is not None:
            issues.append(
                f"Duration {duration_sec}s outside target {target_duration}s +/- {duration_tol}s"
            )
        else:
            issues.append(f"Invalid or missing video duration: {duration_sec}")
    if checks["audio_present"] and not checks["loudness_ok"]:
        issues.append(f"Loudness {audio_lufs} LUFS outside {lufs_target} +/- {lufs_tol} LUFS")
    if checks["audio_present"] and not checks["edge_silence_ok"]:
        issues.append(
            f"Edge silence leading={leading_silence}s trailing={trailing_silence}s exceeds {max_edge_silence}s"
        )

    return {
        "file": mp4_path.as_posix(),
        "width": width,
        "height": height,
        "fps": fps,
        "video_codec": video_codec,
        "pixel_format": pixel_format,
        "audio_codec": audio_codec,
        "duration_sec": duration_sec,
        "audio_lufs": audio_lufs,
        "true_peak_dbtp": true_peak_dbtp,
        "leading_silence_sec": leading_silence,
        "trailing_silence_sec": trailing_silence,
        "file_size_mb": file_size_mb,
        "passed": all(checks.values()),
        "issues": issues,
        "checks": checks,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing OS deterministic media QA tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p_img = sub.add_parser("check-images", help="Validate all images in a visual_manifest.json")
    p_img.add_argument("manifest_path", type=Path, help="Path to visual_manifest.json")
    p_img.add_argument(
        "--min-bytes",
        type=int,
        default=MIN_IMAGE_BYTES_DEFAULT,
        help=f"Minimum file size in bytes (default: {MIN_IMAGE_BYTES_DEFAULT})",
    )

    p_vid = sub.add_parser("check-video", help="Validate an MP4 against video/audio specs")
    p_vid.add_argument("mp4_path", type=Path, help="Path to rendered MP4")
    p_vid.add_argument(
        "--target-duration",
        type=float,
        default=None,
        help="Optional expected video duration in seconds",
    )
    p_vid.add_argument("--width", type=int, default=1080)
    p_vid.add_argument("--height", type=int, default=1920)
    p_vid.add_argument("--fps", type=float, default=30.0)
    p_vid.add_argument("--video-codec", default="h264")
    p_vid.add_argument("--pixel-format", default="yuv420p")
    p_vid.add_argument("--lufs-target", type=float, default=-14.0)
    p_vid.add_argument("--lufs-tol", type=float, default=2.5)
    p_vid.add_argument("--duration-tol", type=float, default=1.5)
    p_vid.add_argument("--max-edge-silence", type=float, default=1.5)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check-images":
        report = check_images(args.manifest_path, min_bytes=args.min_bytes)
    else:
        report = check_video(
            args.mp4_path,
            target_duration=args.target_duration,
            target_width=args.width,
            target_height=args.height,
            target_fps=args.fps,
            target_video_codec=args.video_codec,
            target_pixel_format=args.pixel_format,
            lufs_target=args.lufs_target,
            lufs_tol=args.lufs_tol,
            duration_tol=args.duration_tol,
            max_edge_silence=args.max_edge_silence,
        )
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
