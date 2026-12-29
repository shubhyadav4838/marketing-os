---
name: agency-learn
version: 1.0.0
description: "Extracts repeatable marketing, creative, visual, audio, and editing lessons from manual user fixes or post-publish performance metrics and updates versioned playbooks/*.md safely. Use whenever the user invokes /agency-learn, says '/learn', 'save this lesson', 'remember not to do that again', 'log performance metrics', or finishes patching a draft run. Writes strictly to playbooks/ and never modifies executable code or agent specs."
---

# Agency Learn (Self-Improvement Loop)

Convert concrete run failures, manual human review edits, and real post-publish performance metrics into crisp, testable rules stored in `playbooks/`, so future runs stop repeating mistakes and double down on winning patterns. This skill updates mutable strategy memory only. It does not edit Python/TypeScript code (`core/`, `slices/`), rewrite `AGENTS.md` or `.agents/agents/*/agent.md`, re-render media, or publish content.

## What this skill produces

1. Targeted, deduplicated updates to one or more domain playbooks in `playbooks/`:
   - `playbooks/brand_strategy_lessons.md`
   - `playbooks/ig_research_lessons.md`
   - `playbooks/creative_direction_lessons.md`
   - `playbooks/visual_assets_lessons.md`
   - `playbooks/audio_sfx_lessons.md`
   - `playbooks/video_editor_lessons.md`
2. One appended audit record in `playbooks/experiment_log.jsonl` capturing the evidence, rule action (`ADD | UPDATE | DEPRECATE | NOOP`), and source `run_id` for rollback traceability.

## File boundaries (strict)

- **Read only:** `runs/<run_id>/` (manifests, `qa_report.json`, `storyboard.json`, `content_brief.json`), `brands/<client>/brand_dna.json`, `playbooks/*`, and the current session's review feedback/diff.
- **Write only:** `playbooks/*`
- **Never touch:** `core/`, `slices/`, `.agents/`, `brands/`, `runs/`, or `.env`.

## Evidence & signal fallback ladder

Grade every candidate lesson honestly based on the strongest evidence available:

1. **Tier 1 — Measured Post-Publish Metrics (Highest Weight):** Real 24h/72h platform metrics supplied by the user or analytics export (3-second hold rate, average watch time, completion rate, shares/saves per view, outlier ratio vs. account median). Eligible for immediate `CONFIRMED` status.
2. **Tier 2 — Repeated Human Review Corrections:** A visual, pacing, copy, or QA issue caught by the user during preview inspection (`>= 2` occurrences, or a hard platform constraint like Instagram safe zones). Promotes from `PROVISIONAL` to `CONFIRMED` on second occurrence.
3. **Tier 3 — Single Run Feedback / QA Failure:** A one-off correction from a single draft review or `qa_report.json` failure. Record as `PROVISIONAL` (never over-generalize a single subjective tweak into a permanent global law).

**Degrade gracefully.** Never invent performance metrics or guess why a Reel performed well if no data was given. If the user gives only a vague reaction ("didn't like it"), ask **one** concise clarifying question pinpointing what broke (hook, pacing, visuals, audio, or captions) before writing a rule.

## Before you start (pre-flight check)

1. Identify the **trigger mode**:
   - `review_fix` — user spotted/patched a defect during draft review.
   - `post_publish` — user provided real live metrics (24h/72h stats).
   - `manual_rule` — user explicitly stated a permanent rule to remember.
2. Locate the active `run_id` and `<client>` slug (if tied to a run) and read the target `playbooks/<domain>_lessons.md` file(s) before proposing edits. If `playbooks/` or the target file does not exist yet, initialize it using the Playbook Format below.
3. **Scope check (Global vs. Client):** Determine whether each lesson applies to *all* clients (`scope: global`, e.g., Instagram UI safe zones, caption speed) or *only* this startup (`scope: client:<client-slug>`, e.g., brand-specific visual mood). Never store a client-specific taste preference as a `global` rule.

## Workflow

### Step 1: Extract atomic root-cause lessons (always run)

Distill the feedback, diff, or metrics into **1 to 3** atomic lessons maximum per invocation. Reject vague platitudes ("make better hooks")—every lesson must have:
- **Target Domain:** Exactly one owning subagent playbook (`brand_strategy`, `ig_research`, `creative_direction`, `visual_assets`, `audio_sfx`, or `video_editor`).
- **Condition ("When..."):** The exact situation where the rule triggers.
- **Directive ("Do / Do not..."):** A concrete, verifiable action or numeric threshold.
- **Evidence:** Exact `run_id`, metric delta, or QA bug observed.

### Step 2: Classify metric outcomes (only in `post_publish` mode)

When live 24h/72h metrics are provided, evaluate against the account baseline before writing rules:
- **Winning Signal:** Views `>= 2.5x` account median, OR 3-second hold rate `>= 70%`, OR `(Shares + Saves) / Views >= 3%` → Promote the tested hook/pacing pattern (`POSITIVE` rule).
- **Losing Signal:** Views `<= 0.5x` account median, OR 3-second hold rate `< 50%` → Add a corrective constraint (`NEGATIVE` rule) targeting the drop-off cause.
- **Neutral Signal:** In between → Log to `playbooks/experiment_log.jsonl` only; set playbook action to `NOOP` so noise does not pollute active rules.

### Step 3: Deduplicate, merge & cap playbook size (always run)

Compare each candidate lesson against existing rules in the target `playbooks/<domain>_lessons.md`:
- **Duplicate with same rule:** Choose `NOOP` (or bump `evidence_count` and promote `PROVISIONAL` → `CONFIRMED` if seen again).
- **Refines or conflicts with an older rule:** Choose `UPDATE` (replace the old wording and log the previous rule ID in `experiment_log.jsonl`) or `DEPRECATE` (move superseded rule to the `## Deprecated` archive block).
- **Brand-new pattern:** Choose `ADD` with the next sequential ID (e.g., `VD-004`).
- **Context-Bloat Cap:** Keep **max 25 active rules** per playbook file. If adding a rule exceeds 25, retire or merge the lowest-evidence `PROVISIONAL` rule first so downstream subagents stay lean.

### Step 4: Write playbook & append audit ledger (always run)

1. Apply the minimal patch to the target `playbooks/<domain>_lessons.md` file(s).
2. Append one single-line JSON entry per action to `playbooks/experiment_log.jsonl`.
3. Present a compact summary table to the user showing what changed and how to revert if desired.

## Output format

**1. Domain Playbook File (`playbooks/<domain>_lessons.md`)**

```markdown
---
domain: <brand_strategy | ig_research | creative_direction | visual_assets | audio_sfx | video_editor>
version: <integer incremented on every edit>
last_updated: <YYYY-MM-DD>
active_rule_count: <N>
---

# <Domain> Playbook Lessons

Active rules enforced by the `<subagent-name>` subagent during pre-flight. Max 25 active rules.

## Active Rules

- **[ID-001]** `[CONFIRMED]` `[scope: global]` `[type: NEGATIVE]`
  - **When:** Placing animated Reel captions in HyperFrames or FFmpeg.
  - **Rule:** Keep caption bounding boxes above the bottom 22% safe margin (stricter than default 20%) so multi-line descriptions never collide with caption text.
  - **Evidence:** `run_20261227_01` (manual review fix; confirmed x2)

## Deprecated / Superseded Rules

- ~~**[ID-000]**~~ Superseded by `ID-001` on `2026-12-27`.
```

**2. Audit Ledger Entry (`playbooks/experiment_log.jsonl` — one JSON object per line)**

```json
{"timestamp":"2026-12-27T22:30:00Z","run_id":"run_20261227_01","client":"<client-slug>","trigger":"review_fix","domain":"video_editor","action":"ADD","rule_id":"VE-001","scope":"global","status":"CONFIRMED","evidence":"Bottom caption clipped Reels description overlay on draft review","metrics":null}
```

### Completion Summary (return in chat)
- **Playbooks updated:** `<exact file paths + new version numbers>`
- **Changes applied:** `<Rule ID | Action (ADD/UPDATE/DEPRECATE/NOOP) | Scope | 1-line rule>`
- **Ledger logged:** `playbooks/experiment_log.jsonl`

## Best practices

Write rules as falsifiable checks a subagent can verify before handing off (e.g., *"Cap intro silence at <= 0.15s"* beats *"Make intros snappier"*). Route every lesson to the **earliest upstream subagent** that caused the mistake—if a caption was too long, fix `creative-director`'s word-count rule rather than forcing `video-editor` to shrink the font to unreadability. Keep client-specific aesthetics tagged `[scope: client:<slug>]` so agency-wide playbooks stay clean for future clients.

## Common mistakes to avoid

Do not modify Python/JS/TS source files, `AGENTS.md`, or `.agents/agents/*/agent.md` when running `/agency-learn`. Do not dump full chat transcripts or unedited complaints into playbooks. Do not write more than 3 lessons from a single review session or allow any playbook to exceed 25 active rules. Do not promote a single subjective preference to `[CONFIRMED]` `[scope: global]`. Do not fabricate post-publish metrics when none were supplied.