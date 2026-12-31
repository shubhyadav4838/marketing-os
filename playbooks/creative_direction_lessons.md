---
domain: creative_direction
version: 5
last_updated: 2026-12-31
active_rule_count: 6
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

- **[CD-004]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Structuring storytelling, mini-documentary, founder case-study, contrarian insight, or educational Reels in `storyboard.json`.
  - **Rule:** Default to `narrative_mode: "chained_open_loop"` with a falsifiable `master_loop` contract: Beat 1 (`start_sec < 3.5s`) opens `loop-master` (`loop_role: "open_master"`), middle beats chain micro-loops (`loop_role: "bridge_reopen"`) with a 3–7 word `opens_question` and a 1–3 word verbatim `trigger_word` from `spoken_script`, and the climax beat closes `loop-master` cleanly (`loop_role: "close_master"`, `closes_loop_id: "loop-master"`) inside the final 35% of runtime or final 3 shots. Quiet outro cards use `direct_offer`. Use `narrative_mode: "direct_offer"` for `[CD-001]` short product teasers. Validate via `python -m slices.instagram.storyboard_qa --require-open-loops` and include the `## Loop Chain Map (Stage 3 Approval Gate)` table in `style_guide.md`.
  - **Evidence:** Gate 7 (`MILLIONAIR-6`) architecture upgrade — formalizes falsifiable open-loop retention chains instead of vague prose hooks.

- **[CD-005]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE/POSITIVE]`
  - **When:** Authoring `visual_prompt` and beat metadata for any `open_master` or `bridge_reopen` shot in `chained_open_loop` Reels.
  - **Rule:** Never spoil the payoff visually before the next beat resolves the question. Populate a non-empty `visual_withhold` field stating exactly what subject, name, product, or outcome must stay off-frame or obscured so `visual-assets` and `threejs-animator` depict mystery or symptom first.
  - **Evidence:** Gate 7 (`MILLIONAIR-6`) architecture upgrade — preserves visual curiosity gap across parallel Stage 4 workers.

- **[CD-006]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Directing `score_only_kinetic` or `direct_offer` launch teaser Reels ending on a brand/URL lockup card.
  - **Rule:** Hold the final company-details / URL / wordmark lockup CTA shot for at least **`3.5–4.5s`** so mobile viewers can read the brand name and URL cleanly without pausing. Enforced by `slices.instagram.storyboard_qa` (`FINAL_LOCKUP_HOLD_TOO_SHORT`).
  - **Evidence:** `MILLIONAIR-11` audit of Skyline Infotech V1 (`1.8s`) and V2 draft (`2.5s`) — rushed outro lockups cut off before viewers could read the URL.

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
