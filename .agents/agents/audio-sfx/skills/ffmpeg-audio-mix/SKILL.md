---
name: ffmpeg-audio-mix
description: Synthesizes voiceover via core.elevenlabs_audio, resolves SFX/beds through core.audio_providers (cached SFX v3 + local + procedural fallback), mixes via UTF-8 FFmpeg filter_complex_script to -14.0 LUFS stereo 48 kHz WAV, and emits beat_map.json + verified audio_manifest.json.
---

# Audio Synthesis & FFmpeg Broadcast Mix

Pair `core.elevenlabs_audio` (for narrated voiceover/alignment) with `core.audio_providers` (for cached, pluggable SFX v3 + music bed resolution and deterministic FFmpeg two-pass mixing) so stems stay modular and `master_mix.wav` hits Instagram Reels loudness specs cleanly.

## Step 1: Narrated Voiceover & Alignment (skip for `score_only_kinetic` Reels)

- **Voiceover TTS (`eleven_v4`) — download to `.mp3`, NEVER `.wav`:**
  ```powershell
  .venv\Scripts\python.exe -m core.elevenlabs_audio tts --text-file <script.txt> --out runs/<run_id>/04-audio/voiceover/vo_raw.mp3
  ffmpeg -y -i runs/<run_id>/04-audio/voiceover/vo_raw.mp3 -af "silenceremove=start_periods=1:start_threshold=-45dB:detection=peak" -ar 48000 -ac 2 -c:a pcm_s16le runs/<run_id>/04-audio/voiceover/vo_full.wav
  ```
- **Word-Level Alignment (`scribe_v3` — note `--input`, NOT `--audio`):**
  ```powershell
  .venv\Scripts\python.exe -m core.elevenlabs_audio transcribe --input runs/<run_id>/04-audio/voiceover/vo_full.wav --out runs/<run_id>/04-audio/timestamps.json
  ```
  *(Fallback: Groq Whisper using `GROQ_API_KEY`, or proportional `ffprobe` duration alignment marked `confidence: "directional"`.)*

## Step 2: Resolve Cues & Mix via `core.audio_providers` (all Reels)

Route all `audio_cues[]` (and legacy `music_direction` + `shots[].sfx_cue`) through the pluggable engine instead of calling paid `core.elevenlabs_audio music` or uncached `sfx` directly:

```powershell
.venv\Scripts\python.exe -m core.audio_providers render `
  --storyboard runs/<run_id>/03-direction/storyboard.json `
  --out-dir runs/<run_id>/04-audio `
  --client <client> `
  [--vo runs/<run_id>/04-audio/voiceover/vo_full.wav] `
  [--credit-budget 1500] `
  [--export-sfx-only]
```

What the mixer executes deterministically:
1. Resolves every cue across `local_catalog` -> `elevenlabs_sfx` (`eleven_text_to_sound_v3`, `mp3_44100_128`, `.cache/audio/elevenlabs_sfx/` dedupe) -> future plugins -> `procedural_fallback`.
2. Decodes every stem to `48 kHz` stereo PCM16 WAV (applying onset-trim on `hit`/`impact`/`transition` so transients lock accurately to `beat_map.json`).
3. Writes a BOM-free UTF-8 `-/filter_complex` script (`shell=False`, replacing deprecated `-filter_complex_script` removed in FFmpeg 9+) with `amix=...:normalize=0`, loop crossfades (`acrossfade`), vocal-pocket EQ (`1750 Hz, -4.5 dB`) + `sidechaincompress` ducking when `--vo` is supplied, and `0.0s` leading silence (`<= 15ms` intro fade).
4. Runs two-pass `loudnorm` targeting **`-14.0 LUFS`**, true peak **`<= -1.0 dBTP`**.
5. Optional `--export-sfx-only` renders a companion `-14.0 LUFS` `04-audio/sfx_only.wav` without bed/VO for Reels pairing native IG trending audio.
6. Emits `04-audio/master_mix.wav`, `04-audio/beat_map.json`, `04-audio/timestamps.json` (preserving word timestamps if present), and `04-audio/audio_manifest.json` with measured `ffprobe` / `loudnorm` / `silencedetect` specs plus `providers_used`, `cache_hits`, `estimated_credits`, `actual_credits`, and `fallbacks_triggered`.

*(ElevenLabs Music `POST /v1/music` returns `402` on free tier and is disabled unless `ELEVENLABS_MUSIC_PAID=true` is explicitly set in `.env`.)*

## Step 3: Verify Before Handoff

Confirm `audio_manifest.json` reports `sample_rate_hz: 48000`, `channels: 2`, `integrated_lufs` within `-14.0 ± 2.5 LUFS`, `true_peak_dbtp <= -1.0`, and `leading_silence_sec` / `trailing_silence_sec <= 1.5s`. Record only measured values.
