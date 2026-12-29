---
domain: visual_assets
version: 2
last_updated: 2026-12-28
active_rule_count: 2
---

# Visual Assets Playbook Lessons

Active rules enforced by the `visual-assets` subagent during pre-flight. Max 25 active rules.

## Active Rules

- **[VA-001]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE]`
  - **When:** Creating product UI screens, Kanban boards, timelines, or dashboards.
  - **Rule:** Never render grey wireframe skeleton bars or generic loading placeholders. Use real cropped app UI from `brands/<client>/assets/` or data-rich glassmorphic cards containing real readable labels, active metrics/radial rings, gradient charts, and glowing state indicators.
  - **Evidence:** `run_001` review — grey placeholder bars in Kanban/timeline/Slack scenes broke product immersion.

- **[VA-002]** `[CONFIRMED]` `[scope: global]` `[type: POSITIVE]`
  - **When:** Generating Nano Banana 3 keyframes and Veo 3.1 Lite clips (`max 3` shots) for SaaS Reels.
  - **Rule:** Allocate AI visual/video slots to high-refraction 3D "cinema bridges" (glowing volumetric opening horizon, 3D glass morph transition, luminous logo resolve — matching the quality of the 3D glass rings shot in `run_001`). Compose all `9:16` assets with stacked foreground, mid-ground callout, and blurred background depth instead of small isolated boxes.
  - **Evidence:** `run_001` review — the 3D glass rings shot matched reference craft while centered flat cards felt small on vertical mobile.

## Deprecated / Superseded Rules

<!-- Superseded rules are archived here. -->
