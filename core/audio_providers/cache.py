"""Namespaced content-addressed cache for pluggable audio providers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

CACHE_SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_WS_RE = re.compile(r"\s+")


def default_cache_dir(repo_root: Path = REPO_ROOT) -> Path:
    """Resolve the repo-level audio cache directory (env-overridable)."""
    override = os.environ.get("MARKETING_OS_AUDIO_CACHE_DIR", "").strip()
    if override:
        return Path(override)
    return repo_root / ".cache" / "audio"


def _sanitize_provider_name(provider: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", provider.strip().lower()).strip("_")
    if not cleaned:
        raise ValueError(f"Invalid provider cache namespace: {provider!r}")
    return cleaned


class AudioCache:
    """Stores stems at <base_dir>/<provider>/<sha256>.<ext> with .meta.json sidecar."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = Path(base_dir) if base_dir is not None else default_cache_dir()

    @staticmethod
    def compute_key(
        *,
        provider: str,
        model_id: str,
        output_format: str,
        prompt: str,
        stem_duration_sec: float | None,
        loop: bool,
        prompt_influence: float,
        extra: dict[str, Any] | None = None,
    ) -> str:
        """Compute deterministic SHA-256 key excluding placement fields (cue_id/start_sec/gain)."""
        norm_prompt = _WS_RE.sub(" ", (prompt or "").strip().lower())
        norm_dur = (
            round(round(float(stem_duration_sec) / 0.05) * 0.05, 2)
            if stem_duration_sec is not None
            else None
        )
        payload: dict[str, Any] = {
            "cache_schema_version": CACHE_SCHEMA_VERSION,
            "provider": provider.strip().lower(),
            "model_id": (model_id or "").strip(),
            "output_format": (output_format or "").strip().lower(),
            "prompt": norm_prompt,
            "stem_duration_sec": norm_dur,
            "loop": bool(loop),
            "prompt_influence": round(float(prompt_influence), 2),
        }
        if extra:
            payload["extra"] = extra
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _provider_dir(self, provider: str) -> Path:
        return self.base_dir / _sanitize_provider_name(provider)

    def _meta_path(self, provider: str, key: str) -> Path:
        return self._provider_dir(provider) / f"{key}.meta.json"

    def get(self, provider: str, key: str) -> tuple[Path, dict[str, Any]] | None:
        """Return (audio_path, metadata) on valid hit; evict corrupt or 0-byte entries."""
        meta_path = self._meta_path(provider, key)
        if not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            meta_path.unlink(missing_ok=True)
            return None
        if not isinstance(meta, dict):
            meta_path.unlink(missing_ok=True)
            return None
        ext = str(meta.get("ext") or "").lstrip(".").lower()
        if not ext:
            meta_path.unlink(missing_ok=True)
            return None
        audio_path = self._provider_dir(provider) / f"{key}.{ext}"
        if not audio_path.is_file() or audio_path.stat().st_size <= 0:
            audio_path.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
            return None
        return audio_path, meta

    def put(
        self,
        provider: str,
        key: str,
        source_path: Path,
        ext: str,
        metadata: dict[str, Any],
    ) -> Path:
        """Atomically copy an audio file and sidecar metadata into the provider namespace."""
        if not source_path.is_file() or source_path.stat().st_size <= 0:
            raise ValueError(f"Cannot cache missing or empty audio file: {source_path}")
        clean_ext = ext.lstrip(".").lower()
        if not clean_ext:
            raise ValueError("Cache file extension cannot be empty")

        target_dir = self._provider_dir(provider)
        target_dir.mkdir(parents=True, exist_ok=True)
        audio_path = target_dir / f"{key}.{clean_ext}"
        meta_path = target_dir / f"{key}.meta.json"

        tmp_audio = target_dir / f".{key}.{os.getpid()}.tmp.{clean_ext}"
        tmp_meta = target_dir / f".{key}.{os.getpid()}.tmp.json"
        meta_payload = {
            **metadata,
            "cache_schema_version": CACHE_SCHEMA_VERSION,
            "provider": provider.strip().lower(),
            "cache_key": key,
            "ext": clean_ext,
            "size_bytes": source_path.stat().st_size,
        }
        try:
            shutil.copyfile(source_path, tmp_audio)
            if tmp_audio.stat().st_size <= 0:
                raise ValueError("Copied cache file is empty")
            os.replace(tmp_audio, audio_path)
            tmp_meta.write_text(json.dumps(meta_payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_meta, meta_path)
        except BaseException:
            tmp_audio.unlink(missing_ok=True)
            tmp_meta.unlink(missing_ok=True)
            raise
        return audio_path

    def inspect(self) -> dict[str, Any]:
        """Summarize cache entry counts and byte usage per provider namespace."""
        if not self.base_dir.is_dir():
            return {"base_dir": self.base_dir.as_posix(), "total_entries": 0, "total_bytes": 0, "providers": {}}

        providers: dict[str, dict[str, Any]] = {}
        total_entries = 0
        total_bytes = 0
        for child in sorted(self.base_dir.iterdir()):
            if not child.is_dir():
                continue
            entries = 0
            p_bytes = 0
            for f in child.iterdir():
                if not f.is_file() or f.name.startswith("."):
                    continue
                if f.name.endswith(".meta.json"):
                    entries += 1
                else:
                    p_bytes += f.stat().st_size
            providers[child.name] = {"entries": entries, "bytes": p_bytes}
            total_entries += entries
            total_bytes += p_bytes
        return {
            "base_dir": self.base_dir.as_posix(),
            "total_entries": total_entries,
            "total_bytes": total_bytes,
            "providers": providers,
        }
