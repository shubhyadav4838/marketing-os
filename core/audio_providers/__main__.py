"""CLI entrypoint for Marketing OS pluggable Sound Design Engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from core.audio_providers import build_default_registry, cues_from_storyboard, default_cache_dir, render_audio_timeline
from core.audio_providers.cache import AudioCache
from core.audio_providers.models import ProviderContext


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing OS pluggable audio provider engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="Resolve cues and mix master_mix.wav via FFmpeg")
    p_render.add_argument("--storyboard", type=Path, required=True)
    p_render.add_argument("--out-dir", type=Path, required=True)
    p_render.add_argument("--client", default=None)
    p_render.add_argument("--vo", type=Path, default=None, help="Optional voiceover WAV/MP3 for narrated mode")
    p_render.add_argument("--cache-dir", type=Path, default=None)
    p_render.add_argument("--credit-budget", type=int, default=None)
    p_render.add_argument("--offline", action="store_true", help="Disable cloud providers")
    p_render.add_argument("--dry-run", action="store_true", help="Resolve/estimate credits without FFmpeg mix")
    p_render.add_argument(
        "--export-sfx-only",
        action="store_true",
        help="Also export -14 LUFS sfx_only.wav companion stem (no bed/VO)",
    )

    p_resolve = sub.add_parser("resolve", help="Dry-resolve cues and inspect provider routing")
    p_resolve.add_argument("--storyboard", type=Path, required=True)
    p_resolve.add_argument("--out-dir", type=Path, required=True)
    p_resolve.add_argument("--client", default=None)
    p_resolve.add_argument("--cache-dir", type=Path, default=None)
    p_resolve.add_argument("--credit-budget", type=int, default=1500)
    p_resolve.add_argument("--offline", action="store_true")

    p_cache = sub.add_parser("inspect-cache", help="Inspect namespaced audio cache usage")
    p_cache.add_argument("--cache-dir", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "render":
            result = render_audio_timeline(
                args.storyboard,
                args.out_dir,
                client=args.client,
                vo_path=args.vo,
                cache_dir=args.cache_dir,
                credit_budget=args.credit_budget,
                offline=args.offline,
                dry_run=args.dry_run,
                export_sfx_only=args.export_sfx_only,
            )
        elif args.command == "resolve":
            storyboard = json.loads(args.storyboard.read_text(encoding="utf-8-sig"))
            audio_mode, cues, total_dur = cues_from_storyboard(storyboard)
            ctx = ProviderContext(
                out_dir=args.out_dir,
                cache_dir=args.cache_dir if args.cache_dir is not None else default_cache_dir(),
                client=args.client,
                offline=args.offline,
                dry_run=True,
                credit_budget_ceiling=args.credit_budget,
            )
            reg = build_default_registry()
            resolved = [reg.resolve_cue(cue, ctx).model_dump() for cue in cues]
            result = {
                "audio_mode": audio_mode,
                "total_duration_sec": total_dur,
                "providers_used": ctx.providers_used,
                "cache_hits": ctx.cache_hits,
                "cache_misses": ctx.cache_misses,
                "estimated_credits": ctx.estimated_credits,
                "fallbacks_triggered": ctx.fallbacks_triggered,
                "cues": resolved,
            }
        else:
            cache = AudioCache(args.cache_dir)
            result = cache.inspect()
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
