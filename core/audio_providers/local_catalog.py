"""Local client and shared catalog audio provider (zero credits)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.audio_providers.base import ProviderError
from core.audio_providers.models import AudioCue, AudioStemResult, ProviderContext, VALID_AUDIO_ROLES

AUDIO_EXTENSIONS: frozenset[str] = frozenset({".wav", ".mp3", ".ogg", ".flac", ".m4a"})
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) >= 2}


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


class LocalCatalogProvider:
    """Matches brands/<client>/assets/{audio,music}/ before core/assets/{music,sfx}/."""

    name = "local_catalog"
    supported_roles = VALID_AUDIO_ROLES

    def is_available(self, ctx: ProviderContext) -> tuple[bool, str | None]:
        return True, None

    def estimate_credits(self, cue: AudioCue) -> int:
        return 0

    def _query_tokens(self, cue: AudioCue) -> set[str]:
        tokens = _tokenize(cue.cue_id) | _tokenize(cue.prompt)
        for tag in cue.tags:
            tokens |= _tokenize(tag)
        return tokens

    def _match_catalog_dir(
        self,
        directory: Path,
        cue: AudioCue,
        *,
        source_label: str,
        list_keys: tuple[str, ...],
        allow_direct_scan: bool,
    ) -> AudioStemResult | None:
        if not directory.is_dir():
            return None

        cue_id_low = cue.cue_id.strip().lower()
        tag_set = {t.lower() for t in cue.tags}
        q_tokens = self._query_tokens(cue)

        best_score = 0
        best_path: Path | None = None
        best_meta: dict[str, Any] = {}

        catalog = _load_json_safe(directory / "catalog.json")
        if catalog is not None:
            for key in list_keys:
                entries = catalog.get(key)
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    rel_file = str(entry.get("file") or "").strip()
                    if not rel_file:
                        continue
                    candidate = directory / rel_file
                    if not candidate.is_file() or candidate.stat().st_size <= 0:
                        continue

                    entry_id = str(entry.get("id") or "").strip().lower()
                    entry_role = str(entry.get("role") or "").strip().lower()
                    if entry_role and entry_role != cue.role:
                        continue

                    entry_tags = {str(t).strip().lower() for t in (entry.get("tags") or []) if str(t).strip()}
                    entry_tokens = _tokenize(entry_id) | _tokenize(str(entry.get("mood") or "")) | entry_tags

                    score = 0
                    if entry_id and entry_id == cue_id_low:
                        score = 100
                    elif entry_id and entry_id in tag_set:
                        score = 50
                    else:
                        overlap = len(q_tokens & entry_tokens)
                        if overlap >= 2 or (overlap >= 1 and entry_role == cue.role):
                            score = overlap * 10

                    if score > best_score:
                        best_score = score
                        best_path = candidate
                        best_meta = {
                            "source": source_label,
                            "catalog_id": entry.get("id"),
                            "license": entry.get("license"),
                            "bpm": entry.get("bpm"),
                        }

        if best_path is None and allow_direct_scan:
            for f in sorted(directory.iterdir()):
                if not f.is_file() or f.suffix.lower() not in AUDIO_EXTENSIONS or f.stat().st_size <= 0:
                    continue
                stem_low = f.stem.lower()
                if stem_low == cue_id_low or stem_low in tag_set:
                    score = 90 if stem_low == cue_id_low else 60
                    if score > best_score:
                        best_score = score
                        best_path = f
                        best_meta = {"source": source_label, "matched_by": "filename"}

        if best_path is None:
            return None

        return AudioStemResult(
            cue_id=cue.cue_id,
            role=cue.role,
            provider=self.name,
            file_path=best_path.as_posix(),
            cache_hit=False,
            estimated_credits=0,
            actual_credits=0,
            metadata=best_meta,
        )

    def resolve(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        # 1. Client-specific audio assets (highest precedence).
        if ctx.client:
            client_dirs = (
                (ctx.repo_root / "brands" / ctx.client / "assets" / "audio", "client_audio"),
                (ctx.repo_root / "brands" / ctx.client / "assets" / "music", "client_music"),
            )
            for cdir, label in client_dirs:
                match = self._match_catalog_dir(
                    cdir,
                    cue,
                    source_label=label,
                    list_keys=("tracks", "effects"),
                    allow_direct_scan=True,
                )
                if match is not None:
                    return match

        # 2. Shared repo catalogs (music for bed/ambience; sfx for hits/risers/impacts/transitions).
        if cue.role in ("bed", "ambience"):
            shared_dir = ctx.repo_root / "core" / "assets" / "music"
            list_keys: tuple[str, ...] = ("tracks",)
            label = "core_music_catalog"
        else:
            shared_dir = ctx.repo_root / "core" / "assets" / "sfx"
            list_keys = ("effects",)
            label = "core_sfx_catalog"

        match = self._match_catalog_dir(
            shared_dir,
            cue,
            source_label=label,
            list_keys=list_keys,
            allow_direct_scan=False,
        )
        if match is not None:
            return match

        raise ProviderError(
            self.name,
            "no_match",
            f"No matching local asset found for cue '{cue.cue_id}' (role='{cue.role}')",
        )
