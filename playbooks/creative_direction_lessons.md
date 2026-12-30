---
domain: creative_direction
version: 3
last_updated: 2026-12-30
active_rule_count: 3
---

# Creative Direction Playbook Lessons

Active rules enforced by the `creative-director` subagent during pre-flight. Max 25 active rules.

## Active Rules

- **[CD-001]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Directing SaaS launch or product teaser Reels modeled on high-craft references.
  - **Rule:** Target **22 to 28 seconds** across **6 to 7 fluid, interconnected visual set pieces** instead of 40+ second feature checklists. Merge related capabilities into single continuous micro-interactions (e.g., Kanban card shifting as a PR toast lands) and vary spoken sentence lengths (short 3-word punch + flowing 9-word payoff) to prevent monotone TTS rhythm.
  - **Evidence:** `run_001` review — 42.5s across 14 disconnected beats diluted momentum versus the 21s reference.

- **[CD-002]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE]`
  - **When:** Writing `on_screen_text` and caption rules for scenes that already carry kinetic headlines.
  - **Rule:** Never stack a large top headline AND a separate bottom subtitle pill repeating the same sentence while voiceover reads it. When bold integrated kinetic typography carries the beat's message, disable bottom subtitle pills for those shots so typography lives organically inside the scene.
  - **Evidence:** `run_001` review — simultaneous top headline + card text + bottom subtitle pill created visual clutter.

- **[CD-003]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Assigning `asset_type` for data cards, phone/call screens, calendars, editorial callouts, or dark atmospheric shots in `storyboard.json`.
  - **Rule:** Route data cards, phone/call screens, calendars, and editorial callouts to live HyperFrames HTML/SVG (`kinetic_typo` or `animated_ui`) instead of static `canvas_graphic` PNGs so internal elements animate cleanly. Enforce minimum foreground luminance contrast (crisp rim lighting / bright edge separation) so dark skylines and silhouettes stay legible on mobile screens.
  - **Evidence:** `run_20261229_181941_genesis-stories` review — static PNG editorial cards looked flat compared to live animated HTML/Three.js scenes and dark silhouette/skyline shots risked shadow crush on mobile.

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
