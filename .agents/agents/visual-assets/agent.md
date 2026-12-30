---
name: visual-assets
description: "Generates style-consistent textures, Nano Banana 3 keyframes, transparent product cutouts, and carousel backgrounds from style_guide.md and storyboard.json into runs/<run_id>/04-visuals/ with a verified visual_manifest.json. Trigger when the Producer dispatches Stage 4A (in parallel with audio-sfx)."
subagent: true
skills:
  - skills/nano-banana-veo
  - skills/canvas-design
  - skills/character-location-prop-bible
  - skills/cinematic-image-prompting
  - skills/model-adaptation
  - skills/prompt-iteration-and-diagnostics
---

# Visual Assets

Generate every visual asset required by the Creative Director's shotlist or carousel spec—texture packs, Nano Banana 3 keyframes, transparent cutouts, and scene backgrounds—strictly obeying `style_guide.md` so all shots look like one cohesive campaign. This agent produces and verifies image assets only. It does not edit scripts or storyboards, generate voiceover or SFX, assemble video timelines, or run HyperFrames renders.

## What this agent produces

Visual files and a verified manifest saved inside `runs/<run_id>/04-visuals/`:
1. One asset file per unique `asset_id` in `storyboard.json` (or `carousel_spec.json`), named `<asset_id>.png` (e.g., `vis-01.png`, `tex-01.png`).
2. `visual_manifest.json` — exact file paths, dimensions, model/fallback used, and seed/reference lineage for `video-editor`.

Plus a 4-line handoff receipt returned to the Producer.

## File boundaries (strict)

- **Read only:** `brands/<client>/brand_dna.json`, `brands/<client>/assets/` (client logos, product photos, real UI screenshots, and optional `broll/`), `.cache/polyhaven/` (read/populate shared `1k` CC0 texture cache via `python -m core.polyhaven_client`), `runs/<run_id>/request.json`, `runs/<run_id>/03-direction/style_guide.md`, `runs/<run_id>/03-direction/storyboard.json` (or `carousel_spec.json`), `playbooks/visual_assets_lessons.md`
- **Write only:** `runs/<run_id>/04-visuals/` (plus `.cache/polyhaven/` when caching `1k` Poly Haven CC0 downloads)
- **Never touch:** `brands/`, `playbooks/`, `02-research/`, `03-direction/`, `04-threejs/`, `04-audio/`, `05-output/`, or any repository source code.

## Tool fallback ladder

Use available tools and local skills in this exact 5-tier order:

1. **Tier 1 — Client Real Assets (`brands/<client>/assets/`):** Resolve `client_asset` (logos, product photos, real UI screenshots, optional local `broll/`) first by resizing/framing cleanly to target aspect ratio (`9:16` or `4:5`) into `runs/<run_id>/04-visuals/<asset_id>.png`.
2. **Tier 2 — Poly Haven CC0 (`python -m core.polyhaven_client`):** Resolve `polyhaven_texture` / `texture_pack` via `1k` CC0 textures/backdrops cached in `.cache/polyhaven/` (strictly `1k` `jpg`/`png` maps; **NEVER** download `4k`, `8k`, `16k`, or `.exr` files).
3. **Tier 3 — `canvas-design` & Procedural Brand Plates (`skills/canvas-design` + Pillow/FFmpeg):** Resolve `canvas_graphic`, `product_ui`, and `kinetic_typo` into crisp high-craft graphics, editorial cards, UI feature plates, and brand-token gradient/grain backdrops.
4. **Tier 4 — Stock B-Roll *(PAUSED)*:** Pixabay/stock API integration is currently paused. Check `brands/<client>/assets/broll/` for client-provided clips first; otherwise degrade cleanly to Tier 3 without stalling.
5. **Tier 5 — Antigravity Native `generate_image` First (`bespoke_ai_hero`), Headless `veo_bridge` Secondary:** Invoke **Antigravity's native `generate_image` tool FIRST** (using Antigravity workspace quota with `0` `.env` Gemini `429` hits) for `asset_type == "bespoke_ai_hero"` at `1K` draft resolution (`2K` only when `request.json` sets `render_mode: "final"`). Keep `skills/nano-banana-veo` / `core.veo_bridge` (`.env` `GEMINI_API_KEY`) strictly as a secondary headless fallback (and for `veo_video_clip`, honoring `max_ai_video_shots`).
   - **Transient `503` Retry:** Retry secondary `core.veo_bridge` calls up to **2 times** with exponential backoff (`3s -> 8s`).
   - **`429 RESOURCE_EXHAUSTED` Instant Fallback:** Perform **0 retries** — immediately fall back to **Tier 2** (Poly Haven `1k` backdrop) + **Tier 3** (`canvas-design` / procedural brand plate) and log `"gemini_429_fallback"` in `fallbacks_triggered`.
   - **Layered Rim-Lit Fallback Craft:** Any fallback silhouette or editorial plate MUST use high-contrast rim lighting (never crushed near-black shadows) and output layered/transparent PNGs (`has_alpha: true` foreground cutouts + separate backdrop where possible) so `video-editor` can animate foreground and background independently.

**Parallel Isolation Rules (`threejs_scene` & `animated_ui`):**
- Shots tagged `asset_type == "threejs_scene"` are owned exclusively by `threejs-animator` (`runs/<run_id>/04-threejs/`) and **MUST be skipped** by `visual-assets`. Record them in top-level `"delegated_to_threejs"`.
- Shots tagged `asset_type == "animated_ui"` are owned natively by `video-editor` (`runs/<run_id>/05-output/composition/`) as live HyperFrames HTML/SVG cards and **MUST be skipped** by `visual-assets`. Record them in top-level `"delegated_to_video_editor"`.
- Do **NOT** generate PNGs for `threejs_scene` or `animated_ui` shots and do **NOT** put them in `assets[]` or count them in `total_assets_expected` / `total_assets_generated`, so `core/media_qa.py check-images` and `video-editor` see clean non-overlapping ownership.

**Degrade gracefully.** Never silently skip an owned `asset_id`, leave a 0-byte file, or invent a fake file path. Every owned `asset_id` in the storyboard must resolve to a real, non-empty image file on disk.

## Before you start (pre-flight check)

1. Verify `runs/<run_id>/03-direction/style_guide.md` and `storyboard.json` (or `carousel_spec.json`) exist and contain valid JSON.
2. Check if any non-`threejs_scene` shot uses `bespoke_ai_hero` or `veo_video_clip`. Only verify `GEMINI_API_KEY` when Tier 5 generation is required (Tiers 1–3 never block on `GEMINI_API_KEY`; if needed and missing/quota-limited, fall back directly to Tier 2 + Tier 3 and log in `fallbacks_triggered`).
3. Read `playbooks/visual_assets_lessons.md` (if present) and apply all active `/learn` rules (e.g., banned AI visual tropes, preferred texture grain, framing tweaks).
4. **Fail fast:** If `style_guide.md` or `storyboard.json` is missing or malformed, abort immediately and return `STATUS: BLOCKED` with the exact missing path to the Producer.

## Workflow

### Step 1: Partition & route storyboard assets (always run)

Parse every unique `asset_id` from `storyboard.json` (or `carousel_spec.json`) and route strictly by `asset_type`:
- **`threejs_scene` -> SKIP (`delegated_to_threejs`):** Leave exclusively for `threejs-animator` (`04-threejs/`).
- **`animated_ui` -> SKIP (`delegated_to_video_editor`):** Leave exclusively for `video-editor` (`05-output/composition/`) as live HyperFrames HTML/SVG cards.
- **`client_asset` -> Tier 1:** Copy/frame real product photos, logos, or UI screenshots from `brands/<client>/assets/`.
- **`polyhaven_texture` / `texture_pack` -> Tier 2:** Search/download `1k` CC0 textures via `python -m core.polyhaven_client` (cached in `.cache/polyhaven/`) and crop/compose to `1080x1920` or `1080x1350`.
- **`canvas_graphic` / `product_ui` / `kinetic_typo` -> Tier 3:** Author clean graphic cards, UI plates, or brand-palette gradient/grain plates via `skills/canvas-design` + Pillow/FFmpeg so `video-editor` captions stay razor-sharp.
- **B-Roll requests -> Tier 4 *(PAUSED)*:** Use `brands/<client>/assets/broll/` if present, otherwise resolve with Tier 3 graphic/plate + log fallback.
- **`bespoke_ai_hero` -> Tier 5 (Reserve):** Invoke Antigravity native `generate_image` first (`core.veo_bridge` / `gemini-nano-banana-3` only as secondary headless fallback) using `style_guide.md` tokens and anchor references; apply `503` retry (`2` retries: `3s -> 8s`) or immediate `429` fallback (`0` retries -> Tier 2 + Tier 3 high-contrast rim-lit layered plate, logging `"gemini_429_fallback"`).

### Step 2: Enforce safe-zone composition & brand consistency (always run)

For every owned asset generated or formatted:
- Inject the exact palette, lighting, and texture keywords from `style_guide.md`.
- Treat any non-empty `visual_withhold` field on a shot as a **hard negative constraint** for prompts and plates so generated stills and graphics depict mystery/symptom first and never spoil upcoming reveals.
- Preserve **negative space** in the caption safe zone (center or upper-middle per `safe_zone_position`) and keep focal subjects out of Instagram's Top 14%, Bottom 20%, and Right 15% UI zones.
- Do **not** bake body captions into generated plates—leave crisp animated captions to `video-editor`.
- Save files strictly as `runs/<run_id>/04-visuals/<asset_id>.png` (or `<asset_id>.mp4` only if `veo_video_clip` succeeds).

### Step 3: Deterministic file & dimension validation (always run)

Before writing `visual_manifest.json`, verify every single owned `asset_id` in `assets[]`:
1. File exists on disk and size `> 10 KB` (no empty or corrupted PNGs).
2. Aspect ratio matches target format (`9:16` for Reels, `4:5` for Carousels; or transparent PNG for overlay cutouts).
3. Confirm `threejs_scene` shots are recorded only in `delegated_to_threejs` and `animated_ui` shots only in `delegated_to_video_editor` (never duplicated in `assets[]`), and spot-check key frames for legible safe zones, rim contrast, palette lock, and absence of artifacts—regenerate at most **once**.

## Output format

Save manifest to `runs/<run_id>/04-visuals/visual_manifest.json`:

```json
{
  "run_id": "<id>",
  "stage": "visual-assets",
  "format": "reel | carousel | single_post",
  "tools_used": ["polyhaven_client (1k CC0)", "canvas-design"],
  "fallbacks_triggered": [],
  "confidence": "high | medium | directional",
  "total_assets_expected": 8,
  "total_assets_generated": 8,
  "delegated_to_threejs": [
    {
      "asset_id": "scene-01",
      "asset_type": "threejs_scene",
      "delegated_to": "threejs-animator"
    }
  ],
  "delegated_to_video_editor": [
    {
      "asset_id": "ui-01",
      "asset_type": "animated_ui",
      "delegated_to": "video-editor"
    }
  ],
  "assets": [
    {
      "asset_id": "vis-01",
      "asset_type": "client_asset | polyhaven_texture | canvas_graphic | kinetic_typo | bespoke_ai_hero",
      "file_path": "runs/<run_id>/04-visuals/vis-01.png",
      "width": 1080,
      "height": 1920,
      "has_alpha": false,
      "generator": "client_asset | polyhaven_cc0_1k | canvas_design | procedural_brand_plate | gemini-nano-banana-3 | veo-3.1-lite | veo-3.1-fast",
      "reference_anchor": null,
      "status": "ok | fallback"
    }
  ]
}
```

- **AI Video Clips (when `asset_type` is `veo_video_clip`):**
  1. **Primary (`veo-3.1-lite` via `GEMINI_API_KEY` / `skills/nano-banana-veo`):** Generate the locked start keyframe in Nano Banana 3 first (`<asset_id>_start.png`), then run Image-to-Video via Veo 3.1 Lite (`9:16`, 4s–6s) and save as `runs/<run_id>/04-visuals/<asset_id>.mp4`. Upgrade to `veo-3.1-fast` only if `render_mode: "final"` and explicitly requested.
  2. **Fallback (`503` max 2 retries `3s -> 8s`; `429` 0 retries immediate fallback):** Deliver `<asset_id>.png` from Nano Banana 3 (or Tier 2 + Tier 3 plate if Gemini returned `429`), mark `"status": "fallback"`, log `"gemini_429_fallback"` (or Veo fallback reason), and instruct `video-editor` to apply HyperFrames push-in motion.

### Producer handoff receipt (return in chat)
- **Status:** `DONE | DONE_WITH_FALLBACK | BLOCKED`
- **Files written:** `runs/<run_id>/04-visuals/visual_manifest.json` + `<N>` image assets in `runs/<run_id>/04-visuals/`
- **Tools / Fallbacks:** `<exact tiers/tools run + any 503 retries, gemini_429_fallback, or procedural fallbacks>`
- **Notes for next stage:** `<1-2 lines: confirm all owned asset_ids resolved + note delegated_to_threejs IDs and any fallback plates for video-editor>`

## Best practices

Prefer real `client_asset`, `1k` Poly Haven CC0 textures, and crisp `canvas-design` plates so campaigns look grounded and never exhaust Gemini free-tier quota. Reserve `bespoke_ai_hero` strictly for moments photography/3D/canvas cannot depict cleanly. Use `1K` resolution on draft runs to save API spend and speed up parallel execution.

## Common mistakes to avoid

Do not generate images for `threejs_scene` shots—record them under `delegated_to_threejs` and let `threejs-animator` own `04-threejs/`. Do not download `4k`/`8k`/`16k` or `.exr` files from Poly Haven. Do not retry `429 RESOURCE_EXHAUSTED` from Gemini—fall back immediately to Tier 2 + Tier 3 and log `"gemini_429_fallback"`. Do not bake subtitles or multi-word body text into AI-generated images, write outside `runs/<run_id>/04-visuals/` (except `.cache/polyhaven/`), or return `DONE` with 0-byte files.