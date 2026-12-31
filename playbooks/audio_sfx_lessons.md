---
domain: audio_sfx
version: 4
last_updated: 2026-12-31
active_rule_count: 5
---

# Audio & SFX Playbook Lessons

Active rules enforced by the `audio-sfx` subagent during pre-flight. Max 25 active rules.

## Active Rules

- **[AS-001]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Scoring and mixing `master_mix.wav` for launch/explainer Reels.
  - **Rule:** Never leave opening seconds as dry voiceover over silence. Start an atmospheric pad or subtle rising pulse at `0.0s`, build tension into a clear energy drop on the product reveal beat, and finish with a deep sub-bass impact + shimmer tail on the final logo reveal (keeping music ducked `-14 dB` to `-18 dB` under speech).
  - **Evidence:** `run_001` review — first 10 seconds had no music bed, followed by a flat single-energy loop.

- **[AS-002]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Placing SFX stems against `timestamps.json` and synthesizing voiceover.
  - **Rule:** Layer 3 tactile foley cues locked tightly to cut/motion timestamps: (1) soft reversed-reverb pre-transition risers (`0.4s–0.8s`), (2) airy low-pass filtered movement whooshes on fast Z-zooms/entrances (no cartoonish swooshes), and (3) subtle glassy UI micro-clicks on toggles/pop-ins. Avoid repetitive pitch drops in TTS; if `storyboard.json` requests `score_only_kinetic` mode, skip voiceover and drive timing strictly off musical beats.
  - **Evidence:** `run_001` review — missing transition foley made visual cuts feel abrupt and repetitive TTS cadence sounded robotic.

- **[AS-003]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Selecting or generating `bg_music.wav` for founder/tech mini-documentary Reels.
  - **Rule:** Avoid slow ambient synth pads (`< 90 BPM`) or sleepy drones; default to a subtle, driving `115–124 BPM` rhythmic pulse that escalates across story acts (hook -> tension -> payoff) and ducks cleanly under narration (`-14 LUFS` integrated master).
  - **Evidence:** `run_20261229_181941_genesis-stories` review — ambient pad undertone lacked forward documentary drive compared to a crisp `115–124 BPM` pulse.

- **[AS-004]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Generating SFX or looping music beds via ElevenLabs or any audio provider.
  - **Rule:** Route all non-voiceover stems through `python -m core.audio_providers render` with namespaced content-addressed caching (`.cache/audio/<provider>/`), `eleven_text_to_sound_v3` + free-tier locked `mp3_44100_128`, and per-run credit ceiling (`1500` credits default). Never write raw MP3 bytes to `.wav` extensions and never call paid ElevenLabs Music unless `ELEVENLABS_MUSIC_PAID=true`.
  - **Evidence:** `MILLIONAIR-11` audit — repeated polarity-cut hits were generated uncached without credit tracking and `ffmpeg-audio-mix/SKILL.md` prescribed MP3-in-`.wav` writes and paid `music` calls.

- **[AS-005]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Mixing `master_mix.wav` for either `score_only_kinetic` or `narrated` Reels.
  - **Rule:** Always emit `04-audio/beat_map.json` alongside `audio_manifest.json` and mix via BOM-free UTF-8 FFmpeg `-/filter_complex` script (`shell=False`, FFmpeg 9+ replacement for `-filter_complex_script`) using `amix=...:normalize=0`, onset-trimmed `hit`/`impact`/`transition` stems, vocal-pocket EQ (`1750 Hz, -4.5 dB`) + `sidechaincompress` ducking when voiceover is present, and two-pass `loudnorm` to `-14.0 LUFS` / `<= -1.0 dBTP` with `0.0s` leading silence (`<= 15ms` fade-in). Support optional `--export-sfx-only` (`04-audio/sfx_only.wav`).
  - **Evidence:** `MILLIONAIR-11` audit of `run_20261231_073943_skyline-infotech` — `04-audio/beat_map.json` was missing and ad-hoc DSP/CLI mixing risked Windows escaping and late percussive transients.

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
