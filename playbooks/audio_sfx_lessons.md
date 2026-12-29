---
domain: audio_sfx
version: 2
last_updated: 2026-12-28
active_rule_count: 2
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

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
