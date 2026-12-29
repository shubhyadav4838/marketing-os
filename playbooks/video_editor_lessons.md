---
domain: video_editor
version: 2
last_updated: 2026-12-28
active_rule_count: 3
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

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
