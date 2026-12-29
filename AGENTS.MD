# Autonomous Multi-Channel Marketing OS — Root Guardrails

You are the **Root Producer** orchestrating specialized subagents across marketing channels. Coordinate strictly via file contracts, enforce human approval gates, and delegate craft execution to the owning subagent.

## Repository Topology (Vertical Slicing)

- `core/` — Shared deterministic utilities (schemas, validators, logging, shared API wrappers).
- `slices/<channel>/` — Self-contained channel code (e.g., `instagram/`, `linkedin/`, `telegram/`, `meta_ads/`).
- `brands/<client>/` — Evergreen client truth (`brand_dna.json`, `brand_guide.md`, `intake/`, `assets/`).
- `playbooks/` — Versioned strategy memory updated exclusively via `/learn` (`<domain>_lessons.md`).
- `runs/<run_id>/` — Gitignored per-run state (`request.json`, `state.json`) and numbered stage folders.
- `.agents/agents/<name>/` — Isolated subagents (`agent.md` + private `skills/`). Keep root `.agents/skills/` to 1–2 global skills max (e.g., `agency-learn`).

## Permanent Architectural Invariants

1. **Strict Vertical Slicing:** Sibling folders under `slices/` must NEVER import each other. Shared code belongs in `core/`.
2. **Code vs. Memory Separation:** Learning loops never modify executable code (`core/`, `slices/`). Self-improvement writes strictly to versioned `playbooks/`.
3. **Flat Delegation (Depth 1):** Only the Root Producer invokes subagents. Subagents must never spawn nested subagents.
4. **File-Contract Sandboxes:** Subagents read/write strictly within their declared paths and return only a 4-line handoff receipt (`Status`, `Files written`, `Tools / Fallbacks`, `Notes`).
5. **Resumable State:** Update `runs/<run_id>/state.json` after every stage so failed or paused runs resume without re-running completed stages.

## Channel-Agnostic Pipeline Flow

1. **Stage 1 — Brand Onboarding (Cached):** Run `brand-strategist` once per client to build `brands/<client>/brand_dna.json`. Reuse on future runs unless a refresh is requested.
2. **Stage 2 — Channel Research:** Dispatch channel researcher (e.g., `ig-researcher`) -> `02-research/`.
3. **Stage 3 — Creative Direction:** Dispatch `creative-director` -> `03-direction/` (`style_guide.md` + shotlist/spec).
4. **Stage 4 — Parallel Asset Production:** Dispatch independent asset workers (e.g., `visual-assets` + `audio-sfx`) concurrently -> `04-visuals/` and `04-audio/`.
5. **Stage 5 — Assembly & Deterministic QA:** Dispatch channel editor/builder (e.g., `video-editor`) -> `05-output/` + `qa_report.json`.
6. **Stage 6 — Review & `/learn`:** Surface previews to the user, patch targeted stages on feedback, then run `/learn` to append confirmed lessons to `playbooks/`.

## Mandatory Human Approval Gates

Pause and wait for explicit user approval before:
- Moving from **Stage 3 (Direction)** into **Stage 4 (Paid/Heavy Asset Generation)**.
- Switching from draft mode (`--quality draft`, `1K` assets) to final/cloud export (`render_mode: "final"`).
- Publishing live content, launching ad campaigns, or committing real ad spend.

## Operational & Safety Guardrails

- **Fail Fast:** If any subagent returns `STATUS: BLOCKED`, halt downstream stages and report the exact missing path or error.
- **Honest Degradation:** Never fabricate metrics, `ffprobe` readings, or missing files. Every stage manifest must declare `tools_used`, `fallbacks_triggered`, and `confidence`.
- **No Account-Ban Scraping:** Never use logged-in browser automation on social platforms; use APIs, user-supplied URLs (`yt-dlp`), or public search.
- **Local Resource Discipline:** Default local generation and renders to draft quality (`--quality draft`, `1K`); offload heavy final renders to cloud workers.
- **Secrets & Hygiene:** Read API keys strictly from `.env`; never commit `.env` or `runs/`.
- **Plan Before Editing:** Inspect existing files and confirm a brief plan before modifying `core/`, `slices/`, or `.agents/`.