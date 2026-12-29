---
name: nano-banana-veo
description: Generates 9:16 and 4:5 keyframes, anchor textures, FLF transition bridges, and Veo I2V hero clips using core.veo_bridge and GEMINI_API_KEY, then validates images via core.media_qa.
---

# Nano Banana 3 & Veo Bridge (`core.veo_bridge`)

Use the repository's deterministic Python CLI instead of external `gemini-api` binaries so every call reads `GEMINI_API_KEY` from `.env`, logs retries cleanly, and honors 8GB RAM / draft-mode defaults.

## Commands (run via `.venv\Scripts\python.exe`)

1. **Generate Keyframe / Anchor / Cutout (`gemini-nano-banana-3`):**
   ```powershell
   .venv\Scripts\python.exe -m core.veo_bridge keyframe --prompt "<prompt>" --out runs/<run_id>/04-visuals/<asset_id>.png --aspect 9:16 --size 1K
   ```
   - Use `--aspect 4:5` for Carousels; use `--size 2K` only when `render_mode == "final"`.
   - Pass `--ref runs/<run_id>/04-visuals/vis-01.png` (or `brands/<client>/assets/<file>`) to anchor style/character continuity across shots.

2. **Generate First/Last-Frame Bridge (`gemini-omni-1.2-flash`):**
   ```powershell
   .venv\Scripts\python.exe -m core.veo_bridge bridge --first <start.png> --last <end.png> --prompt "<motion>" --out runs/<run_id>/04-visuals/<asset_id>.mp4
   ```

3. **Generate Single-Image Hero I2V Clip:**
   ```powershell
   .venv\Scripts\python.exe -m core.veo_bridge hero --image <start.png> --prompt "<motion>" --out runs/<run_id>/04-visuals/<asset_id>.mp4
   ```

4. **Offline Frame Extraction / Speed-Ramp:**
   ```powershell
   .venv\Scripts\python.exe -m core.veo_bridge extract-frame --video <in.mp4> --time 0.5 --out <frame.png>
   .venv\Scripts\python.exe -m core.veo_bridge ramp --video <in.mp4> --speed 1.25 --out <out.mp4>
   ```

5. **Mandatory Image Manifest QA (`core.media_qa`):**
   ```powershell
   .venv\Scripts\python.exe -m core.media_qa check-images runs/<run_id>/04-visuals/visual_manifest.json
   ```

## Guardrails

- Cap AI video hero clips strictly to `model_preferences.max_ai_video_shots` (default max `3`).
- On transient `429` / `503` errors after backoff retries, fall back to a static Nano Banana 3 PNG or Pillow procedural brand-palette plate—never leave missing or `<= 10 KB` files.
- Leave negative space in Instagram safe zones (Top `14%`, Bottom `20%`, Right `15%`) and never bake body subtitles into generated frames.
