"""Reusable Gemini Nano Banana 3 keyframe, Gemini Omni 1.2 Flash I2V/FLF bridge, and FFmpeg speed-ramp helper.

Uses strictly Python stdlib + ffmpeg/ffprobe on PATH so it runs cleanly without third-party pip packages.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
API_BASE = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class BridgeAPIError(RuntimeError):
    """Raised when the Gemini API returns a terminal or schema error."""

    def __init__(self, status_code: int | None, message: str, body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def _load_api_key() -> str:
    env_val = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_val:
        return env_val

    env_file = REPO_ROOT / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "GEMINI_API_KEY":
                cleaned = value.strip().strip('"').strip("'")
                if cleaned:
                    return cleaned
    raise RuntimeError("GEMINI_API_KEY is not set in environment or .env")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if mime in ("image/png", "image/jpeg", "image/webp"):
        return mime
    return "image/png"


def _require_binary(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Required binary '{name}' not found on PATH")
    return found


def _run_subprocess(cmd: list[str], *, context: str) -> subprocess.CompletedProcess[str]:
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
        raise RuntimeError(f"{context} failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def _probe_video(video_path: Path) -> dict[str, Any]:
    ffprobe_bin = _require_binary("ffprobe")
    proc = _run_subprocess(
        [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(video_path),
        ],
        context=f"ffprobe {video_path.name}",
    )
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    fmt = data.get("format", {})
    raw_dur = fmt.get("duration") or (v_stream.get("duration") if v_stream else None)
    return {
        "path": video_path.as_posix(),
        "size_bytes": video_path.stat().st_size if video_path.is_file() else 0,
        "has_video": v_stream is not None,
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "pix_fmt": v_stream.get("pix_fmt") if v_stream else None,
        "width": int(v_stream["width"]) if v_stream and v_stream.get("width") else None,
        "height": int(v_stream["height"]) if v_stream and v_stream.get("height") else None,
        "r_frame_rate": v_stream.get("r_frame_rate") if v_stream else None,
        "duration_sec": float(raw_dur) if raw_dur is not None else None,
        "audio_streams": len(a_streams),
    }


def _http_json_with_backoff(
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    retries: int = 4,
    base_delay: float = 2.0,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    req_headers = dict(headers or {})
    body_bytes = None
    if payload is not None:
        body_bytes = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    delays = [base_delay, base_delay * 3.0, base_delay * 7.5, base_delay * 15.0]
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (400, 401, 403, 404):
                raise BridgeAPIError(
                    exc.code,
                    f"Gemini API HTTP {exc.code} on {method} {url}: {err_body}",
                    err_body,
                ) from exc
            if exc.code in RETRY_STATUSES and attempt < retries:
                time.sleep(delays[min(attempt, len(delays) - 1)])
                continue
            raise BridgeAPIError(
                exc.code,
                f"Gemini API HTTP {exc.code} after {attempt + 1} attempt(s): {err_body}",
                err_body,
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < retries:
                time.sleep(delays[min(attempt, len(delays) - 1)])
                continue
            raise BridgeAPIError(None, f"Network error calling {url}: {exc}") from exc

    raise BridgeAPIError(None, f"Exhausted retries calling {url}")


def _download_bytes_with_backoff(url: str, *, api_key: str, retries: int = 3) -> bytes:
    delays = [2.0, 6.0, 15.0]
    headers = {"x-goog-api-key": api_key}
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=180.0) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in RETRY_STATUSES and attempt < retries:
                time.sleep(delays[min(attempt, len(delays) - 1)])
                continue
            raise BridgeAPIError(exc.code, f"Download HTTP {exc.code} for {url}: {err_body}", err_body) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < retries:
                time.sleep(delays[min(attempt, len(delays) - 1)])
                continue
            raise BridgeAPIError(None, f"Download network error for {url}: {exc}") from exc
    raise BridgeAPIError(None, f"Exhausted download retries for {url}")


def _extract_image_bytes(resp: dict[str, Any]) -> bytes:
    for cand in resp.get("candidates", []):
        content = cand.get("content", {})
        for part in content.get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    raise BridgeAPIError(None, f"No inline image returned by generateContent: {json.dumps(resp)[:800]}")


def _extract_video_payload(resp: dict[str, Any]) -> tuple[bytes | None, str | None]:
    items: list[dict[str, Any]] = []
    for key in ("outputs", "content"):
        val = resp.get(key)
        if isinstance(val, list):
            items.extend(x for x in val if isinstance(x, dict))

    for step in resp.get("steps", []) if isinstance(resp.get("steps"), list) else []:
        if not isinstance(step, dict):
            continue
        for key in ("outputs", "content"):
            val = step.get(key)
            if isinstance(val, list):
                items.extend(x for x in val if isinstance(x, dict))

    output_video = resp.get("output_video")
    if isinstance(output_video, dict):
        items.append(output_video)

    for item in items:
        item_type = str(item.get("type", "")).lower()
        mime = str(item.get("mime_type") or item.get("mimeType") or "").lower()
        is_video = item_type == "video" or mime.startswith("video/") or any(
            k in item for k in ("video_uri", "videoUri", "file_uri")
        )
        if not is_video:
            inline = item.get("inlineData") or item.get("inline_data")
            if isinstance(inline, dict) and str(inline.get("mimeType") or inline.get("mime_type") or "").startswith("video/"):
                if inline.get("data"):
                    return base64.b64decode(inline["data"]), None
            continue

        if item.get("data"):
            return base64.b64decode(item["data"]), None
        for uri_key in ("uri", "file_uri", "video_uri", "videoUri", "gcs_uri"):
            if item.get(uri_key):
                return None, str(item[uri_key])

    return None, None


def generate_keyframe(
    prompt: str,
    output_path: Path,
    *,
    reference_image: Path | None = None,
    aspect_ratio: str = "16:9",
    width: int = 1920,
    height: int = 1080,
    model: str = "gemini-nano-banana-3",
) -> dict[str, Any]:
    """Generate a keyframe via Gemini Nano Banana 3 and normalize it to exact dimensions via FFmpeg."""
    if not prompt.strip():
        raise ValueError("Keyframe prompt cannot be empty")
    ffmpeg_bin = _require_binary("ffmpeg")
    api_key = _load_api_key()

    parts: list[dict[str, Any]] = []
    if reference_image is not None:
        if not reference_image.is_file():
            raise FileNotFoundError(f"Reference image not found: {reference_image}")
        parts.append(
            {
                "inlineData": {
                    "mimeType": _guess_mime(reference_image),
                    "data": base64.b64encode(reference_image.read_bytes()).decode("ascii"),
                }
            }
        )
    parts.append({"text": prompt})

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect_ratio},
        },
    }
    url = f"{API_BASE}/models/{model}:generateContent"
    resp = _http_json_with_backoff(
        url,
        payload=payload,
        headers={"x-goog-api-key": api_key},
        method="POST",
    )
    img_bytes = _extract_image_bytes(resp)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_tmp = output_path.with_name(f".{output_path.stem}_raw.png")
    _atomic_write_bytes(raw_tmp, img_bytes)
    try:
        vf = f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,crop={width}:{height}"
        _run_subprocess(
            [ffmpeg_bin, "-y", "-i", str(raw_tmp), "-vf", vf, "-frames:v", "1", str(output_path)],
            context=f"normalize keyframe {output_path.name}",
        )
    finally:
        raw_tmp.unlink(missing_ok=True)

    probe = _probe_video(output_path)
    if not probe["has_video"] or probe["width"] != width or probe["height"] != height:
        raise RuntimeError(f"Normalized keyframe validation failed for {output_path}: {probe}")
    return {
        "output_path": output_path.as_posix(),
        "model": model,
        "width": probe["width"],
        "height": probe["height"],
        "size_bytes": probe["size_bytes"],
        "reference_image": reference_image.as_posix() if reference_image else None,
    }


def generate_video_clip(
    prompt: str,
    start_image: Path,
    output_raw_path: Path,
    *,
    end_image: Path | None = None,
    duration_sec: int = 3,
    resolution: str = "720p",
    aspect_ratio: str = "16:9",
    model: str = "gemini-omni-1.2-flash",
    poll_interval_sec: float = 5.0,
    max_wait_sec: float = 300.0,
) -> dict[str, Any]:
    """Generate raw video via Gemini Omni 1.2 Flash Interactions API (single-image I2V or dual-image FLF)."""
    if not prompt.strip():
        raise ValueError("Video prompt cannot be empty")
    if not start_image.is_file():
        raise FileNotFoundError(f"Start image not found: {start_image}")
    if end_image is not None and not end_image.is_file():
        raise FileNotFoundError(f"End image not found: {end_image}")
    if not (3 <= int(duration_sec) <= 10):
        raise ValueError("duration_sec must be between 3 and 10 for Omni 1.2 Flash I2V/FLF")

    api_key = _load_api_key()
    input_items: list[dict[str, Any]] = [
        {
            "type": "image",
            "data": base64.b64encode(start_image.read_bytes()).decode("ascii"),
            "mime_type": _guess_mime(start_image),
        }
    ]
    if end_image is not None:
        input_items.append(
            {
                "type": "image",
                "data": base64.b64encode(end_image.read_bytes()).decode("ascii"),
                "mime_type": _guess_mime(end_image),
            }
        )
    input_items.append({"type": "text", "text": prompt})

    payload = {
        "model": model,
        "input": input_items,
        "generation_config": {
            "video_config": {
                "task": "image_to_video",
            }
        },
        "response_format": {
            "type": "video",
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": f"{int(duration_sec)}s",
            "delivery": "inline",
        },
        "background": True,
    }

    headers = {"x-goog-api-key": api_key}
    created = _http_json_with_backoff(
        f"{API_BASE}/interactions",
        payload=payload,
        headers=headers,
        method="POST",
    )

    interaction_id = created.get("id")
    status = str(created.get("status", "")).lower()
    current = created
    deadline = time.monotonic() + max_wait_sec

    while status not in ("completed", "failed", "cancelled"):
        if not interaction_id:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for interaction {interaction_id} after {max_wait_sec}s")
        time.sleep(poll_interval_sec)
        current = _http_json_with_backoff(
            f"{API_BASE}/interactions/{interaction_id}",
            headers=headers,
            method="GET",
        )
        status = str(current.get("status", "")).lower()

    if status in ("failed", "cancelled"):
        raise BridgeAPIError(None, f"Interaction {interaction_id} ended with status={status}: {json.dumps(current)[:1000]}")

    video_bytes, video_uri = _extract_video_payload(current)
    if video_bytes is None and video_uri:
        video_bytes = _download_bytes_with_backoff(video_uri, api_key=api_key)
    if not video_bytes:
        raise BridgeAPIError(None, f"Completed interaction {interaction_id} returned no video payload: {json.dumps(current)[:1000]}")

    _atomic_write_bytes(output_raw_path, video_bytes)
    probe = _probe_video(output_raw_path)
    if not probe["has_video"] or probe["size_bytes"] <= 10_240:
        raise RuntimeError(f"Raw video failed validation ({output_raw_path}): {probe}")

    return {
        "interaction_id": interaction_id,
        "mode": "flf_bridge" if end_image is not None else "hero_i2v",
        "model": model,
        "resolution": resolution,
        "requested_duration_sec": int(duration_sec),
        "raw_path": output_raw_path.as_posix(),
        "probe": probe,
    }


def speed_ramp_video(
    input_path: Path,
    output_path: Path,
    *,
    target_duration_sec: float,
    curve: str = "ease_in_out",
    alpha: float = 0.65,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> dict[str, Any]:
    """Strip native audio (-an), speed-ramp input video, and normalize to H.264 1920x1080 30fps."""
    if not input_path.is_file():
        raise FileNotFoundError(f"Input video not found: {input_path}")
    if target_duration_sec <= 0.1:
        raise ValueError("target_duration_sec must be > 0.1")
    if curve not in ("ease_in_out", "linear"):
        raise ValueError("curve must be 'ease_in_out' or 'linear'")
    if curve == "ease_in_out" and not (0.0 < alpha <= 0.85):
        raise ValueError("alpha for ease_in_out must be in (0.0, 0.85] to remain strictly monotonic")

    ffmpeg_bin = _require_binary("ffmpeg")
    in_probe = _probe_video(input_path)
    t_in = in_probe.get("duration_sec")
    if not t_in or t_in <= 0:
        raise RuntimeError(f"Could not determine input duration for {input_path}: {in_probe}")

    if curve == "linear" or alpha <= 0.0:
        setpts_expr = f"({target_duration_sec:.6f}/{t_in:.6f})*(PTS-STARTPTS)"
    else:
        u_expr = f"clip((PTS-STARTPTS)*TB/{t_in:.6f},0,1)"
        setpts_expr = (
            f"({target_duration_sec:.6f}/TB)*({u_expr}+({alpha:.6f}/(2*PI))*sin(2*PI*{u_expr}))"
        )

    vf = (
        f"setpts='{setpts_expr}',"
        f"fps={fps},"
        f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"format=yuv420p"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output_path.with_name(f".{output_path.stem}_tmp{output_path.suffix}")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_path),
        "-an",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-g",
        "15",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-t",
        f"{target_duration_sec:.4f}",
        str(tmp_out),
    ]
    _run_subprocess(cmd, context=f"speed_ramp_video {output_path.name}")
    os.replace(tmp_out, output_path)

    out_probe = _probe_video(output_path)
    out_dur = out_probe.get("duration_sec") or 0.0
    if (
        not out_probe["has_video"]
        or out_probe["video_codec"] != "h264"
        or out_probe["pix_fmt"] != "yuv420p"
        or out_probe["audio_streams"] != 0
        or out_probe["width"] != width
        or out_probe["height"] != height
        or abs(out_dur - target_duration_sec) > 0.08
    ):
        raise RuntimeError(f"Speed-ramped video failed QA ({output_path}): {out_probe}")

    return {
        "input_path": input_path.as_posix(),
        "output_path": output_path.as_posix(),
        "input_duration_sec": round(t_in, 4),
        "target_duration_sec": target_duration_sec,
        "curve": curve,
        "alpha": alpha if curve == "ease_in_out" else 0.0,
        "probe": out_probe,
    }


def extract_frame(video_path: Path, time_sec: float, output_png: Path) -> dict[str, Any]:
    """Extract a single frame PNG cleanly from a video timestamp."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video not found: {video_path}")
    ffmpeg_bin = _require_binary("ffmpeg")
    output_png.parent.mkdir(parents=True, exist_ok=True)
    _run_subprocess(
        [ffmpeg_bin, "-y", "-ss", f"{time_sec:.4f}", "-i", str(video_path), "-frames:v", "1", str(output_png)],
        context=f"extract_frame {output_png.name}",
    )
    probe = _probe_video(output_png)
    return {
        "video_path": video_path.as_posix(),
        "time_sec": time_sec,
        "output_png": output_png.as_posix(),
        "width": probe["width"],
        "height": probe["height"],
        "size_bytes": probe["size_bytes"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gemini keyframe, FLF bridge, hero I2V, and FFmpeg speed-ramp CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_kf = sub.add_parser("keyframe", help="Generate a 1920x1080 keyframe or anchor via Nano Banana 3")
    p_kf.add_argument("--prompt", required=True)
    p_kf.add_argument("--out", type=Path, required=True)
    p_kf.add_argument("--reference", type=Path, default=None)
    p_kf.add_argument("--aspect-ratio", default="16:9")
    p_kf.add_argument("--width", type=int, default=1920)
    p_kf.add_argument("--height", type=int, default=1080)
    p_kf.add_argument("--model", default="gemini-nano-banana-3")

    p_br = sub.add_parser("bridge", help="Generate FLF transition bridge + strip audio + speed-ramp")
    p_br.add_argument("--prompt", required=True)
    p_br.add_argument("--start-image", type=Path, required=True)
    p_br.add_argument("--end-image", type=Path, required=True)
    p_br.add_argument("--raw-out", type=Path, required=True)
    p_br.add_argument("--out", type=Path, required=True)
    p_br.add_argument("--raw-sec", type=int, default=3)
    p_br.add_argument("--target-sec", type=float, required=True)
    p_br.add_argument("--curve", choices=("ease_in_out", "linear"), default="ease_in_out")
    p_br.add_argument("--alpha", type=float, default=0.65)
    p_br.add_argument("--resolution", default="720p")
    p_br.add_argument("--aspect-ratio", default="16:9")
    p_br.add_argument("--width", type=int, default=1920)
    p_br.add_argument("--height", type=int, default=1080)
    p_br.add_argument("--fps", type=int, default=30)
    p_br.add_argument("--model", default="gemini-omni-1.2-flash")

    p_hr = sub.add_parser("hero", help="Generate single-image hero I2V clip + strip audio + retime")
    p_hr.add_argument("--prompt", required=True)
    p_hr.add_argument("--start-image", type=Path, required=True)
    p_hr.add_argument("--raw-out", type=Path, required=True)
    p_hr.add_argument("--out", type=Path, required=True)
    p_hr.add_argument("--raw-sec", type=int, default=4)
    p_hr.add_argument("--target-sec", type=float, required=True)
    p_hr.add_argument("--curve", choices=("ease_in_out", "linear"), default="linear")
    p_hr.add_argument("--alpha", type=float, default=0.0)
    p_hr.add_argument("--resolution", default="720p")
    p_hr.add_argument("--aspect-ratio", default="16:9")
    p_hr.add_argument("--width", type=int, default=1920)
    p_hr.add_argument("--height", type=int, default=1080)
    p_hr.add_argument("--fps", type=int, default=30)
    p_hr.add_argument("--model", default="gemini-omni-1.2-flash")

    p_rm = sub.add_parser("ramp", help="Offline speed-ramp and audio-strip an existing video")
    p_rm.add_argument("--in", dest="input_path", type=Path, required=True)
    p_rm.add_argument("--out", type=Path, required=True)
    p_rm.add_argument("--target-sec", type=float, required=True)
    p_rm.add_argument("--curve", choices=("ease_in_out", "linear"), default="ease_in_out")
    p_rm.add_argument("--alpha", type=float, default=0.65)
    p_rm.add_argument("--width", type=int, default=1920)
    p_rm.add_argument("--height", type=int, default=1080)
    p_rm.add_argument("--fps", type=int, default=30)

    p_ex = sub.add_parser("extract-frame", help="Extract a single PNG frame from a video")
    p_ex.add_argument("--in", dest="video_path", type=Path, required=True)
    p_ex.add_argument("--time-sec", type=float, required=True)
    p_ex.add_argument("--out", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "keyframe":
            result = generate_keyframe(
                args.prompt,
                args.out,
                reference_image=args.reference,
                aspect_ratio=args.aspect_ratio,
                width=args.width,
                height=args.height,
                model=args.model,
            )
        elif args.command == "bridge":
            gen_res = generate_video_clip(
                args.prompt,
                args.start_image,
                args.raw_out,
                end_image=args.end_image,
                duration_sec=args.raw_sec,
                resolution=args.resolution,
                aspect_ratio=args.aspect_ratio,
                model=args.model,
            )
            ramp_res = speed_ramp_video(
                args.raw_out,
                args.out,
                target_duration_sec=args.target_sec,
                curve=args.curve,
                alpha=args.alpha,
                width=args.width,
                height=args.height,
                fps=args.fps,
            )
            result = {"generated": gen_res, "ramped": ramp_res}
        elif args.command == "hero":
            gen_res = generate_video_clip(
                args.prompt,
                args.start_image,
                args.raw_out,
                end_image=None,
                duration_sec=args.raw_sec,
                resolution=args.resolution,
                aspect_ratio=args.aspect_ratio,
                model=args.model,
            )
            ramp_res = speed_ramp_video(
                args.raw_out,
                args.out,
                target_duration_sec=args.target_sec,
                curve=args.curve,
                alpha=args.alpha,
                width=args.width,
                height=args.height,
                fps=args.fps,
            )
            result = {"generated": gen_res, "ramped": ramp_res}
        elif args.command == "ramp":
            result = speed_ramp_video(
                args.input_path,
                args.out,
                target_duration_sec=args.target_sec,
                curve=args.curve,
                alpha=args.alpha,
                width=args.width,
                height=args.height,
                fps=args.fps,
            )
        else:
            result = extract_frame(args.video_path, args.time_sec, args.out)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
