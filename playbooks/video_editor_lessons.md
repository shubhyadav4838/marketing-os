---
domain: video_editor
version: 5
last_updated: 2026-12-31
active_rule_count: 7
---

# Video Editor Playbook Lessons

Active rules enforced by the `video-editor` subagent during pre-flight. Max 25 active rules.

## Active Rules

- **[VE-001]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Animating any UI panel, text reveal, or camera move in HyperFrames.
  - **Rule:** Never use `linear` or default CSS `ease`. Use Expo-Out (`cubic-bezier(0.16, 1, 0.3, 1)`) or spring physics for entrances/camera pushes, and Expo-In (`cubic-bezier(0.7, 0, 0.84, 0)`) accelerating into exits/cuts. Stagger child elements (`0ms` container -> `+80ms` headline -> `+140ms` inner widgets -> `+220ms` floating badges) and apply continuous subtle ambient float (`±4px`) so no frame freezes static.
  - **Evidence:** `run_001` review — uniform linear dot/bar motion felt rigid like slides.

- **[VE-002]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Moving from one shot/beat to the next in a SaaS launch or explainer Reel.
  - **Rule:** Avoid hard cuts to blank frames. Maintain visual continuity across cuts using Z-axis camera pushes (zooming into a focal card until it morphs into the next beat) or depth recession (pushing the outgoing card back with `scale(0.85)`, `blur(6px)`, `opacity(0.35)` so it becomes the living background layer for the incoming beat), paired with subtle motion blur on fast moves.
  - **Evidence:** `run_001` review — 14 isolated centered cards broke flow compared to NeuraFlow's continuous camera glide.

- **[VE-003]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Rendering dark-mode SaaS Reels on a `9:16` (`1080x1920`) canvas.
  - **Rule:** Wrap all scenes inside one persistent atmospheric stage layer: soft top-down radial volumetric light cone (god-ray glow), faint drifting light dust particles, and subtle film/noise grain (prevents dark gradient banding). Style UI cards with frosted glass (`backdrop-filter`), directional top-left white/cyan specular rim highlights, and blurred secondary background cards so there are no empty black voids above/below centered elements.
  - **Evidence:** `run_001` review — flat dark-navy background and uniform 1px borders lacked depth and contrast.

- **[VE-004]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Assembling non-3D shots and bottom captions for Square-in-9:16 Reels in HyperFrames.
  - **Rule:** Never leave any shot as an un-animated static image—every non-3D shot must have continuous GSAP motion spanning 100% of its duration (subtle `1.0 -> 1.07` Ken Burns drift, staggered element reveals, animated SVG/HUD details, or subtle film-grain/light sweep). Style bottom captions in Square-in-9:16 Reels as horizontally centered bold editorial typography in the bottom black bar (`y: 1470–1530px`, clean shadow, zero left-aligned pill box).
  - **Evidence:** `run_20261229_181941_genesis-stories` review — static PNG plates felt frozen next to live Three.js scenes and left-aligned pill captions clashed with centered Square-in-9:16 framing.

- **[VE-005]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Styling word-synced captions in `compositions/captions.html` (or ASS fallback subtitles) for Reels with `trigger_word` metadata.
  - **Rule:** Never flash every spoken word to accent red. Keep non-trigger words in neutral `var(--brandInk)` (`opacity: 0.78 -> 1.0` on spoken timestamp) and reserve `var(--brandAccent)` (WCAG 2.1 contrast `>= 4.5:1` against background) exclusively for `.cap-word--trigger` spans matched by position within each `shot_id`'s slice in `04-audio/timestamps.json` (punctuation-stripped, case-insensitive). Animate trigger words with `scale: 1.0 -> 1.06 -> 1.03` (`0.14s`, `expo.out` per `[VE-001]`) and hold accent color through group exit. Preserve `[CD-002]` bottom-caption suppression on `kinetic_typo` shots (highlight `trigger_word` inside the integrated kinetic headline instead). In FFmpeg ASS fallback, emit inline BGR `{\c&HBBGGRR&}`...`{\r}`.
  - **Evidence:** Gate 7 (`MILLIONAIR-6`) audit of `run_20261229_195622_genesis-stories` — flashing every word `#E63946` eliminated contrast for true curiosity `trigger_word` highlights.

- **[VE-006]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** `storyboard.json` explicitly sets `loop_progress_track.enabled: true` (opt-in; default `false`).
  - **Rule:** Mount `compositions/loop-track.html` as pure inline SVG (`< 4 KB`, 0 WebGL, no `filter: drop-shadow()` or `<feGaussianBlur>`, `window.__timelines["loop-track"] = tl`) with `pathLength="100"`, CSS `stroke-dasharray: 100 120; stroke-dashoffset: 110`, and GSAP `{ strokeDashoffset: 0, autoRound: false }`. Transition the left ring from closed to broken accent open ring (`stroke-dasharray: 76 24`) on `open_master`, progress across 3–6 nodes, and resolve the right end-cap per `end_state` (`"sealed"` or `"open_hook"`). Place collision-free inside safe zones: `x: 170..910px, y: 310..348px` below a compact `chapter-bar` (`y: 274..304px`), or standalone at `x: 170..910px, y: 292..334px`, with `data-layout-ignore="true"`.
  - **Evidence:** Gate 7 (`MILLIONAIR-6`) architecture upgrade — adds a zero-RAM-bloat visual retention progress cue without crowding Instagram UI safe margins.

- **[VE-007]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Assembling beat-synced or `score_only_kinetic` Reels (and narrated Reels with `04-audio/beat_map.json`).
  - **Rule:** Consume `04-audio/beat_map.json` alongside `04-audio/timestamps.json` to lock visual cuts, polarity flashes, risers, and wordmark fill-snaps directly to exact audio hit `markers[].time_sec` instead of hardcoded storyboard estimates.
  - **Evidence:** `MILLIONAIR-11` audit of `run_20261231_073943_skyline-infotech` — beat markers were stuffed into `timestamps.json` instead of a dedicated `beat_map.json` contract.

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
