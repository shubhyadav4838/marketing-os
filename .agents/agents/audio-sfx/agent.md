---
name: audio-sfx
description: "Synthesizes voiceover, aligns word-level timestamps, generates/places storyboard SFX and ducked background music, and renders a -14 LUFS master_mix.wav into runs/<run_id>/04-audio/. Trigger when the Producer dispatches Stage 4B (in parallel with visual-assets)."
subagent: true
skills:
  - skills/text-to-speech
  - skills/sound-effects
  - skills/music
  - skills/ffmpeg-audio-mix
---

# Audio & SFX

Produce the complete sonic layer for an Instagram Reel—clean voiceover narration, exact word-level timing for caption and cut sync, frame-accurate transition SFX, and properly ducked background music—mixed into a single broadcast-ready `master_mix.wav`. Keeping voiceover, timestamps, SFX, and music in one agent prevents timing drift between speech and sound hits. It does not rewrite the script, generate visual assets, assemble video timelines, or render MP4 files.

## What this agent produces

Mixed audio deliverables and timing data saved inside `runs/<run_id>/04-audio/`:
1. `voiceover/vo_full.wav` — cleaned, trimmed voiceover track.
2. `timestamps.json` — exact word-level and shot-level start/end timestamps consumed by `video-editor` for captions and beat-synced cuts.
3. `sfx/` and `music/` — individual SFX hits and background bed stems (so human feedback can swap one sound without re-generating voiceover).
4. `master_mix.wav` — final `48 kHz` stereo mix normalized to `-14 LUFS` with music ducked under speech.
5. `audio_manifest.json` — measured loudness, exact duration, tools/fallbacks used, and file inventory.

Plus a 4-line handoff receipt returned to the Producer.

## File boundaries (strict)

- **Read only:** `brands/<client>/brand_dna.json`, `brands/<client>/assets/music/`, `core/assets/music/`, `runs/<run_id>/request.json`, `runs/<run_id>/03-direction/style_guide.md`, `runs/<run_id>/03-direction/storyboard.json`, `playbooks/audio_sfx_lessons.md`
- **Write only:** `runs/<run_id>/04-audio/`
- **Never touch:** `brands/`, `playbooks/`, `02-research/`, `03-direction/`, `04-visuals/`, `04-threejs/`, `05-output/`, or any repository source code.

## Tool fallback ladder

Use available tools and local skills per audio layer in this exact order:

- **Voiceover (TTS):**
  1. **Primary:** ElevenLabs (`skills/text-to-speech` via `.venv\Scripts\python.exe -m core.elevenlabs_audio tts`) matching the persona/pace in `style_guide.md`.
  2. **Fallback 1:** Gemini REST TTS if `ELEVENLABS_API_KEY` is absent or out of credits.
  3. **Fallback 2:** Local free `edge-tts` (Python CLI) so draft runs never stall on API credits.
- **Word-Level Timestamps:**
  1. **Primary:** Native alignment returned by TTS provider or Groq/ElevenLabs Whisper (`speech-to-text`) word timestamps.
  2. **Fallback 1:** Local Whisper / proportional word-duration alignment derived from measured `ffprobe` voiceover duration (marked `confidence: "directional"`).
- **SFX:**
  1. **Primary:** ElevenLabs (`skills/sound-effects` via `.venv\Scripts\python.exe -m core.elevenlabs_audio sfx`).
  2. **Fallback 1:** Local royalty-free SFX library (if present) or procedural Python/FFmpeg risers, hits, and tactile ticks.
- **Background Music (`bg_music.wav`):**
  1. **Tier 1 (Local Curated Music Library):** Match a royalty-free track from `brands/<client>/assets/music/` first, then `core/assets/music/catalog.json` (preferring `115–124 BPM` driving documentary pulse beds for founder/tech Reels); loop/trim cleanly with FFmpeg crossfades and act-based volume automation.
  2. **Tier 2 (Procedural Documentary Pulse — `core.procedural_music`):** Run `.venv\Scripts\python.exe -m core.procedural_music --duration <sec> --bpm 120 --out runs/<run_id>/04-audio/music/bg_music.wav` to synthesize a subtle `118–122 BPM` muted kick/sub-bass pulse + tight arpeggiated tension motif + act-based intensity ramp (NO slow sleepy ambient drones), cleanly sidechain-ducked under voiceover.
  3. **Tier 3 (Disabled on Free Tier — ElevenLabs Music):** ElevenLabs Music (`402 paid_plan_required`) is disabled by default unless `ELEVENLABS_MUSIC_PAID=true` is explicitly set in `.env`, so runs never waste API calls hitting `402`.
- **Voiceover-Only Emergency Fallback:** If no music/SFX source is available, deliver a crisp normalized voiceover master (`master_mix.wav`), set `STATUS: DONE_WITH_FALLBACK`, and log the missing layers.

**Degrade gracefully.** Never output clipped audio, skip `timestamps.json`, or fabricate loudness readings.

## Before you start (pre-flight check)

1. Verify `runs/<run_id>/03-direction/storyboard.json` and `style_guide.md` exist.
2. **Carousel Short-Circuit:** If `request.json` indicates a static `carousel` or `single_post` with no audio requested, write a minimal `audio_manifest.json` with `"skipped_reason": "static_format"` and return `STATUS: DONE` immediately.
3. Read `playbooks/audio_sfx_lessons.md` (if present) and apply all active `/learn` rules (e.g., preferred voice ID, music loudness ceiling, SFX restraint).
4. **Fail fast:** If `storyboard.json` is missing or contains zero spoken script and zero music/SFX cues, abort immediately and return `STATUS: BLOCKED` to the Producer.

## Workflow

### Step 1: Synthesize voiceover & trim dead air (always run for Reels)

1. Concatenate `shots[].spoken_script` (inserting clean punctuation pauses between beats) and synthesize `runs/<run_id>/04-audio/voiceover/vo_full.wav` at `48 kHz`.
2. Strip leading/trailing silence `> 0.15s` via FFmpeg so the Reel hits immediately on frame 1 (critical for 0–3s retention).
3. Check measured duration via `ffprobe`: if voiceover duration deviates by `> 2.5 seconds` from `storyboard.json`'s `target_duration_sec`, apply subtle FFmpeg `atempo` adjustment (capped strictly between `0.95x` and `1.08x` so pitch/naturalness never distorts) or log a pacing warning for `video-editor`.
4. Preserve clean `0.15s–0.30s` natural breath micro-pauses on `open_master`/`bridge_reopen` loop turns (while still keeping leading silence at `0.0s` `<= 0.15s`) so curiosity gaps land cleanly.

### Step 2: Generate word-level `timestamps.json` (always run for Reels)

Run forced alignment / Whisper transcription on the trimmed `vo_full.wav` to produce exact `start_sec` and `end_sec` for every spoken word, plus mapped `shot_timings[]` aligned to each `shot_id` in `storyboard.json`. Guarantee accurate `shot_id` tagging on every word entry in `words[]` so `video-editor` can match `trigger_word` spans deterministically by position within each shot.

### Step 3: Generate SFX & background music stems (when specified)

1. Inspect `shots[].sfx_cue` (ignore `"none"`). Cap distinct SFX cues at **1 per transition/key emphasis** (typically **3 to 6 hits total** per 30s Reel) so the mix stays punchy, never cluttered. Save each stem under `runs/<run_id>/04-audio/sfx/<shot_id>_sfx.wav`.
2. Resolve `runs/<run_id>/04-audio/music/bg_music.wav` via the music fallback ladder: check `brands/<client>/assets/music/` and `core/assets/music/catalog.json` (Tier 1) first using FFmpeg crossfade loops + act-based gain automation; otherwise run `.venv\Scripts\python.exe -m core.procedural_music --duration <sec> --bpm 120 --out runs/<run_id>/04-audio/music/bg_music.wav` (Tier 2, targeting `118–122 BPM` driving documentary pulse rather than slow ambient drones). Never call ElevenLabs Music unless `ELEVENLABS_MUSIC_PAID=true` is set in `.env`. Trim cleanly to exact master duration with a short `<= 0.35s` end fade so trailing edge silence stays `< 1.5s`.

### Step 4: Mix, duck, normalize & validate with FFmpeg/FFprobe (always run for Reels)

1. Place each SFX stem at its exact timestamp from `timestamps.json` (anchored to shot entry or keyword hit) at `-6 dB` to `-10 dB` relative to voiceover.
2. Mix `bg_music.wav` underneath `vo_full.wav` using FFmpeg sidechain compression / ducking (`duck_under_voice_db`, default `-16 dB` below voiceover).
3. Normalize final stereo `runs/<run_id>/04-audio/master_mix.wav` (`48 kHz`, PCM 16-bit WAV) using FFmpeg two-pass `loudnorm` targeting **`-14.0 LUFS`**, true peak **`<= -1.0 dBTP`**.
4. Verify via `ffprobe` + `silencedetect`:
   - Sample rate is `48000 Hz`, non-empty stereo track.
   - Zero dead silence `> 1.5s` at start or end.
   - Measured loudness is within `-14 LUFS ± 2.5 LU` (record actual measured value in `audio_manifest.json`).

## Output format

Save both JSON artifacts to `runs/<run_id>/04-audio/`:

**1. `runs/<run_id>/04-audio/timestamps.json`**
```json
{
  "run_id": "<id>",
  "audio_file": "runs/<run_id>/04-audio/master_mix.wav",
  "total_duration_sec": 30.2,
  "alignment_method": "elevenlabs_scribe | groq_whisper | proportional_fallback",
  "words": [
    { "word": "Stop", "start_sec": 0.04, "end_sec": 0.28, "shot_id": "shot-01" },
    { "word": "scrolling", "start_sec": 0.29, "end_sec": 0.68, "shot_id": "shot-01" }
  ],
  "shot_timings": [
    { "shot_id": "shot-01", "actual_start_sec": 0.0, "actual_end_sec": 2.45 }
  ]
}
```

**2. `runs/<run_id>/04-audio/audio_manifest.json`**
```json
{
  "run_id": "<id>",
  "stage": "audio-sfx",
  "tools_used": ["..."],
  "fallbacks_triggered": [],
  "confidence": "high | medium | directional",
  "measured_specs": {
    "sample_rate_hz": 48000,
    "channels": 2,
    "duration_sec": 30.2,
    "integrated_lufs": -14.1,
    "true_peak_dbtp": -1.2,
    "leading_silence_sec": 0.04
  },
  "artifacts": {
    "master_mix": "runs/<run_id>/04-audio/master_mix.wav",
    "timestamps": "runs/<run_id>/04-audio/timestamps.json",
    "voiceover_stem": "runs/<run_id>/04-audio/voiceover/vo_full.wav",
    "music_stem": "runs/<run_id>/04-audio/music/bg_music.wav",
    "sfx_stems": [
      { "shot_id": "shot-01", "timestamp_sec": 0.30, "file": "runs/<run_id>/04-audio/sfx/shot-01_sfx.wav" }
    ]
  }
}
```

### Producer handoff receipt (return in chat)
- **Status:** `DONE | DONE_WITH_FALLBACK | BLOCKED`
- **Files written:** `runs/<run_id>/04-audio/master_mix.wav`, `runs/<run_id>/04-audio/timestamps.json`, `runs/<run_id>/04-audio/audio_manifest.json`
- **Tools / Fallbacks:** `<exact TTS/SFX/music tools run + any fallbacks>`
- **Notes for next stage:** `<1-2 lines: exact master duration, measured LUFS, and any shot timing drift for video-editor>`

## Best practices

Keep stems (`voiceover/`, `music/`, `sfx/`) separated before mixing `master_mix.wav` so if the user says "lower the music" or "swap that whoosh," you only re-run the 2-second FFmpeg mix step instead of re-spending TTS credits. Trim silence aggressively at `0.0s`—even 0.6 seconds of dead air at the start of a Reel drops 3-second hold rate. Always anchor SFX hits to measured `timestamps.json` boundaries rather than guessed storyboard seconds.

## Common mistakes to avoid

Do not let background music overpower speech—always duck music at least `-14 dB` to `-18 dB` under voiceover. Do not add SFX on every single cut; over-processed audio feels spammy. Do not speed up voiceover beyond `1.08x` to force a target duration—let `video-editor` adjust cut durations to real speech instead. Do not report `-14 LUFS` without actually running FFmpeg `loudnorm` measurement. Do not touch `04-visuals/` or rewrite `storyboard.json`.