---
name: ffmpeg-audio-mix
description: Synthesizes voiceover/SFX/music via core.elevenlabs_audio, aligns word-level timestamps, ducks music under speech, normalizes to -14.0 LUFS stereo 48 kHz WAV via FFmpeg, and verifies specs with ffprobe.
---

# Audio Synthesis & FFmpeg Broadcast Mix

Pair `core.elevenlabs_audio` (using `ELEVENLABS_API_KEY` from `.env` inside `.venv`) with deterministic FFmpeg two-pass mixing and `ffprobe` QA so stems stay modular and `master_mix.wav` hits Instagram Reels loudness specs cleanly.

## Step 1: Generate Audio Stems (`.venv\Scripts\python.exe -m core.elevenlabs_audio`)

- **Voiceover TTS (`eleven_v4`):**
  ```powershell
  .venv\Scripts\python.exe -m core.elevenlabs_audio tts --text-file <script.txt> --out runs/<run_id>/04-audio/voiceover/vo_full.wav
  ```
- **Word-Level Alignment (`scribe_v3`):**
  ```powershell
  .venv\Scripts\python.exe -m core.elevenlabs_audio transcribe --audio runs/<run_id>/04-audio/voiceover/vo_full.wav --out runs/<run_id>/04-audio/timestamps.json
  ```
  *(Fallback: Groq Whisper using `GROQ_API_KEY`, or proportional `ffprobe` duration alignment marked `confidence: "directional"`.)*
- **SFX & Background Music:**
  ```powershell
  .venv\Scripts\python.exe -m core.elevenlabs_audio sfx --prompt "<cue>" --duration 1.2 --out runs/<run_id>/04-audio/sfx/<shot_id>_sfx.wav
  .venv\Scripts\python.exe -m core.elevenlabs_audio music --prompt "<mood and BPM>" --duration-ms 30000 --out runs/<run_id>/04-audio/music/bg_music.wav
  ```
  *(List pre-made voices with `voices`; use `edge-tts` or procedural FFmpeg risers/whooshes if ElevenLabs credits are unavailable.)*

## Step 2: Trim, Duck & Mix via FFmpeg

1. **Trim leading/trailing silence `> 0.15s`** on `vo_full.wav` (`silenceremove`) so frame 1 hits immediately; verify via `ffprobe`. Keep `atempo` corrections strictly within `0.95`–`1.08`.
2. **Duck music `-14 dB` to `-18 dB` under speech** (`sidechaincompress` / volume envelope) and place 3–6 crisp SFX stems anchored to `timestamps.json` boundaries at `-6 dB` to `-10 dB` relative to voiceover.
3. **Two-pass `loudnorm` to `48 kHz` stereo PCM WAV:**
   - Target integrated loudness **`-14.0 LUFS`** (`± 2.5 LU`) and true peak **`<= -1.0 dBTP`**.
   - Write final mix strictly to `runs/<run_id>/04-audio/master_mix.wav`.

## Step 3: Verify Before Handoff

Run `ffprobe` + `ffmpeg` (`loudnorm` print_format=json and `silencedetect=noise=-45dB:d=0.5`) to measure exact `sample_rate_hz` (`48000`), `channels` (`2`), `duration_sec`, `integrated_lufs`, `true_peak_dbtp`, and leading/trailing silence (`<= 1.5s`). Record only measured numbers in `audio_manifest.json`.
