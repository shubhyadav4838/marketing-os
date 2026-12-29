"""Shared zero-key Poly Haven CC0 client with strict 1k / non-EXR caps.

Usage:
    python -m core.polyhaven_client search --type textures --query "concrete" --limit 3
    python -m core.polyhaven_client files --type textures --id concrete
    python -m core.polyhaven_client download --type textures --id concrete --maps diffuse,rough,nor_gl
    python -m core.polyhaven_client self-test
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "MarketingOS/1.0 (https://github.com/shubhyadav4838; automated-marketing-pipeline)"
API_BASE = "https://api.polyhaven.com"
ALLOWED_TYPES = ("textures", "hdris")
LOCKED_RESOLUTION = "1k"
CACHE_ROOT = Path(__file__).resolve().parent.parent / ".cache" / "polyhaven"

_TEXTURE_KEY_ALIASES: dict[str, str] = {
    "diffuse": "diffuse",
    "albedo": "diffuse",
    "col": "diffuse",
    "color": "diffuse",
    "rough": "rough",
    "roughness": "rough",
    "nor_gl": "nor_gl",
    "arm": "arm",
    "ao": "ao",
    "ambient_occlusion": "ao",
    "bump": "bump",
    "displacement": "displacement",
    "disp": "displacement",
    "height": "displacement",
}
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _validate_asset_type(asset_type: str) -> str:
    norm = asset_type.strip().lower()
    if norm not in ALLOWED_TYPES:
        raise ValueError(f"Unsupported asset_type {asset_type!r}; expected one of {ALLOWED_TYPES}")
    return norm


def _validate_asset_id(asset_id: str) -> str:
    cleaned = asset_id.strip()
    if not cleaned or not _SAFE_ID_RE.match(cleaned):
        raise ValueError(f"Invalid Poly Haven asset_id {asset_id!r}")
    return cleaned


def _http_get_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_get_json(url: str, timeout: int = 20) -> Any:
    raw = _http_get_bytes(url, timeout=timeout)
    return json.loads(raw.decode("utf-8"))


def _extract_non_exr_1k_entry(res_block: dict[str, Any], preferred_formats: tuple[str, ...]) -> dict[str, Any] | None:
    if not isinstance(res_block, dict):
        return None
    for fmt in preferred_formats:
        candidate = res_block.get(fmt)
        if not isinstance(candidate, dict):
            continue
        url = str(candidate.get("url", "")).strip()
        if not url:
            continue
        clean_path = urllib.parse.urlparse(url).path.lower()
        if fmt == "exr" or clean_path.endswith(".exr"):
            continue
        return {
            "format": fmt,
            "url": url,
            "size": candidate.get("size"),
            "md5": candidate.get("md5"),
            "resolution": LOCKED_RESOLUTION,
        }
    return None


def filter_1k_files(files_payload: dict[str, Any], asset_type: str) -> dict[str, dict[str, Any]]:
    """Extract only 1k non-EXR PBR texture maps or 1k HDRI lighting files."""
    norm_type = _validate_asset_type(asset_type)
    if not isinstance(files_payload, dict):
        return {}

    filtered: dict[str, dict[str, Any]] = {}
    if norm_type == "textures":
        for raw_key, map_obj in files_payload.items():
            canonical = _TEXTURE_KEY_ALIASES.get(str(raw_key).strip().lower())
            if not canonical or canonical in filtered or not isinstance(map_obj, dict):
                continue
            one_k = map_obj.get(LOCKED_RESOLUTION)
            entry = _extract_non_exr_1k_entry(one_k, ("jpg", "png"))
            if entry:
                filtered[canonical] = entry
        return filtered

    # For HDRIs, strictly pull hdri.1k.hdr (avoid un-sized ~24MB tonemapped JPEGs and .exr).
    hdri_block = files_payload.get("hdri")
    if isinstance(hdri_block, dict):
        one_k = hdri_block.get(LOCKED_RESOLUTION)
        entry = _extract_non_exr_1k_entry(one_k, ("hdr", "jpg", "png"))
        if entry:
            filtered["hdr"] = entry
    return filtered


def _enrich_hit(slug: str, asset_type: str, score: float | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": slug,
        "name": slug,
        "type": asset_type,
        "categories": [],
        "tags": [],
    }
    if score is not None:
        item["score"] = round(float(score), 4)
    try:
        info = _http_get_json(f"{API_BASE}/info/{urllib.parse.quote(slug)}")
        if isinstance(info, dict):
            item["name"] = str(info.get("name") or slug)
            item["categories"] = list(info.get("categories") or [])
            item["tags"] = list(info.get("tags") or [])
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
        pass
    return item


def search_assets(asset_type: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search Poly Haven textures or hdris, falling back to /assets filtering if needed."""
    norm_type = _validate_asset_type(asset_type)
    safe_limit = max(1, min(int(limit), 20))
    clean_query = query.strip()

    if clean_query:
        params = urllib.parse.urlencode({"q": clean_query, "t": norm_type})
        try:
            payload = _http_get_json(f"{API_BASE}/search?{params}")
            results = payload.get("results") if isinstance(payload, dict) else None
            if isinstance(results, list):
                hits: list[dict[str, Any]] = []
                for row in results:
                    if not isinstance(row, dict):
                        continue
                    slug = str(row.get("slug") or "").strip()
                    if not slug or not _SAFE_ID_RE.match(slug):
                        continue
                    hits.append(_enrich_hit(slug, norm_type, row.get("score")))
                    if len(hits) >= safe_limit:
                        break
                return hits
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            pass

    assets = _http_get_json(f"{API_BASE}/assets?{urllib.parse.urlencode({'t': norm_type})}")
    if not isinstance(assets, dict):
        return []

    tokens = [tok for tok in clean_query.lower().split() if tok]
    matches: list[dict[str, Any]] = []
    for slug, meta in assets.items():
        if not isinstance(meta, dict) or not _SAFE_ID_RE.match(str(slug)):
            continue
        haystack = " ".join(
            [
                str(slug),
                str(meta.get("name", "")),
                " ".join(str(c) for c in (meta.get("categories") or [])),
                " ".join(str(t) for t in (meta.get("tags") or [])),
            ]
        ).lower()
        if all(tok in haystack for tok in tokens):
            matches.append(
                {
                    "id": str(slug),
                    "name": str(meta.get("name") or slug),
                    "type": norm_type,
                    "categories": list(meta.get("categories") or []),
                    "tags": list(meta.get("tags") or []),
                }
            )
            if len(matches) >= safe_limit:
                break
    return matches


def get_1k_files(asset_id: str, asset_type: str = "textures") -> dict[str, dict[str, Any]]:
    """Fetch and strictly filter /files/{asset_id} to 1k non-EXR assets."""
    clean_id = _validate_asset_id(asset_id)
    norm_type = _validate_asset_type(asset_type)
    payload = _http_get_json(f"{API_BASE}/files/{urllib.parse.quote(clean_id)}")
    return filter_1k_files(payload, norm_type)


def _atomic_download(url: str, dest_path: Path) -> int:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_name(f"{dest_path.name}.tmp")
    data = _http_get_bytes(url, timeout=60)
    if not data:
        raise RuntimeError(f"Empty download received from {url}")
    try:
        tmp_path.write_bytes(data)
        os.replace(tmp_path, dest_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return len(data)


def download_asset(
    asset_type: str,
    asset_id: str,
    maps: list[str] | None = None,
    dest_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Download 1k CC0 maps into .cache/polyhaven/<type>/<id>/ and optionally copy to dest_dir."""
    norm_type = _validate_asset_type(asset_type)
    clean_id = _validate_asset_id(asset_id)
    available = get_1k_files(clean_id, asset_type=norm_type)
    if not available:
        raise RuntimeError(f"No 1k non-EXR files available for {norm_type}/{clean_id}")

    if maps:
        req = [m.strip().lower() for m in maps if m.strip()]
        if "all" in req:
            selected_keys = list(available.keys())
        else:
            missing = [m for m in req if m not in available]
            if missing:
                raise KeyError(
                    f"Requested map(s) {missing} not in 1k available maps {list(available.keys())} for {clean_id}"
                )
            selected_keys = req
    elif norm_type == "textures":
        preferred = [m for m in ("diffuse", "rough", "nor_gl") if m in available]
        selected_keys = preferred if preferred else list(available.keys())
    else:
        selected_keys = ["hdr"] if "hdr" in available else list(available.keys())

    cache_dir = CACHE_ROOT / norm_type / clean_id
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest_path_root = Path(dest_dir) if dest_dir else None
    if dest_path_root:
        dest_path_root.mkdir(parents=True, exist_ok=True)

    downloaded: list[dict[str, Any]] = []
    for map_name in selected_keys:
        entry = available[map_name]
        filename = Path(urllib.parse.urlparse(entry["url"]).path).name
        if not filename:
            raise RuntimeError(f"Could not determine filename from URL {entry['url']!r}")
        cache_path = cache_dir / filename
        expected_size = entry.get("size")
        cache_hit = (
            cache_path.is_file()
            and cache_path.stat().st_size > 0
            and (not isinstance(expected_size, int) or cache_path.stat().st_size == expected_size)
        )
        if not cache_hit:
            _atomic_download(entry["url"], cache_path)

        copied_to: str | None = None
        if dest_path_root:
            copied_file = dest_path_root / filename
            shutil.copy2(cache_path, copied_file)
            copied_to = str(copied_file)

        downloaded.append(
            {
                "map": map_name,
                "resolution": LOCKED_RESOLUTION,
                "format": entry["format"],
                "cache_path": str(cache_path),
                "copied_to": copied_to,
                "bytes": cache_path.stat().st_size,
                "cached": cache_hit,
            }
        )

    return {
        "asset_id": clean_id,
        "type": norm_type,
        "resolution": LOCKED_RESOLUTION,
        "cache_dir": str(cache_dir),
        "files": downloaded,
    }


def run_self_test() -> dict[str, Any]:
    """Verify strict 1k-only / zero-EXR filtering invariants offline."""
    assert LOCKED_RESOLUTION == "1k"
    sample_tex = {
        "Diffuse": {
            "1k": {
                "jpg": {"url": "https://dl.polyhaven.org/Textures/jpg/1k/c/c_diff_1k.jpg", "size": 100},
                "png": {"url": "https://dl.polyhaven.org/Textures/png/1k/c/c_diff_1k.png", "size": 200},
                "exr": {"url": "https://dl.polyhaven.org/Textures/exr/1k/c/c_diff_1k.exr", "size": 900},
            },
            "4k": {"jpg": {"url": "https://dl.polyhaven.org/Textures/jpg/4k/c/c_diff_4k.jpg", "size": 5000}},
            "8k": {"png": {"url": "https://dl.polyhaven.org/Textures/png/8k/c/c_diff_8k.png", "size": 9000}},
        },
        "Rough": {
            "1k": {"exr": {"url": "https://dl.polyhaven.org/Textures/exr/1k/c/c_rough_1k.exr", "size": 800}},
            "4k": {"jpg": {"url": "https://dl.polyhaven.org/Textures/jpg/4k/c/c_rough_4k.jpg", "size": 4000}},
        },
        "nor_gl": {
            "1k": {"png": {"url": "https://dl.polyhaven.org/Textures/png/1k/c/c_nor_gl_1k.png", "size": 300}},
        },
        "nor_dx": {
            "1k": {"jpg": {"url": "https://dl.polyhaven.org/Textures/jpg/1k/c/c_nor_dx_1k.jpg", "size": 250}},
        },
    }
    tex_out = filter_1k_files(sample_tex, "textures")
    assert set(tex_out.keys()) == {"diffuse", "nor_gl"}, f"Unexpected keys: {tex_out}"
    assert tex_out["diffuse"]["format"] == "jpg"
    assert tex_out["nor_gl"]["format"] == "png"
    assert all(v["resolution"] == "1k" and not v["url"].endswith(".exr") for v in tex_out.values())

    sample_hdri = {
        "hdri": {
            "1k": {
                "exr": {"url": "https://dl.polyhaven.org/HDRIs/exr/1k/a/a_1k.exr", "size": 5000},
                "hdr": {"url": "https://dl.polyhaven.org/HDRIs/hdr/1k/a/a_1k.hdr", "size": 1500},
            },
            "16k": {"hdr": {"url": "https://dl.polyhaven.org/HDRIs/hdr/16k/a/a_16k.hdr", "size": 999999}},
        },
        "tonemapped": {"url": "https://dl.polyhaven.org/HDRIs/extra/Tonemapped/a.jpg", "size": 24000000},
    }
    hdri_out = filter_1k_files(sample_hdri, "hdris")
    assert set(hdri_out.keys()) == {"hdr"}, f"Unexpected HDRI keys: {hdri_out}"
    assert hdri_out["hdr"]["format"] == "hdr" and hdri_out["hdr"]["resolution"] == "1k"
    return {"self_test": "passed", "locked_resolution": LOCKED_RESOLUTION, "exr_allowed": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-key Poly Haven 1k CC0 client")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", help="Search Poly Haven textures or hdris")
    p_search.add_argument("--type", required=True, choices=ALLOWED_TYPES)
    p_search.add_argument("--query", required=True)
    p_search.add_argument("--limit", type=int, default=5)

    p_files = sub.add_parser("files", help="List filtered 1k non-EXR files for an asset ID")
    p_files.add_argument("--type", default="textures", choices=ALLOWED_TYPES)
    p_files.add_argument("--id", required=True)

    p_dl = sub.add_parser("download", help="Download 1k non-EXR files into .cache/polyhaven/")
    p_dl.add_argument("--type", required=True, choices=ALLOWED_TYPES)
    p_dl.add_argument("--id", required=True)
    p_dl.add_argument("--maps", default=None, help="Comma-separated map names or 'all'")
    p_dl.add_argument("--dest", default=None, help="Optional destination directory to copy files into")

    sub.add_parser("self-test", help="Run offline 1k/no-EXR filter assertions")

    args = parser.parse_args(argv)
    if args.command == "self-test":
        result = run_self_test()
    elif args.command == "search":
        result = search_assets(args.type, args.query, limit=args.limit)
    elif args.command == "files":
        result = get_1k_files(args.id, asset_type=args.type)
    elif args.command == "download":
        maps_list = [m.strip() for m in args.maps.split(",") if m.strip()] if args.maps else None
        result = download_asset(args.type, args.id, maps=maps_list, dest_dir=args.dest)
    else:
        raise ValueError(f"Unknown command: {args.command}")

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
