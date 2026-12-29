# Brand Guide: PulseBoard

Client: `pulseboard` | Updated: `2026-12-28` | Confidence: `medium`
Tools used: `read_file`, `search_web`, `local_skill:brand` (Fallback 1: Founder Intake + Light Web Check)

## Brand Analogy & Positioning
- **Analogy:** PulseBoard is a self-updating sprint radar for 5–40 person engineering and product teams, without manual Jira ticket chores or buried Slack blockers.
- **Core Offer & Mechanism:** Lightweight real-time sprint and project tracker that turns messy specs, live GitHub PRs, and Slack blocker threads into one frosted-glass sprint board that updates itself and flags slip risk automatically. Demo offer: free tier up to 5 seats, plus a 14-day free trial with one-click CSV, Linear, or Jira import. Primary CTA: *Try PulseBoard free — link in bio.*
- **Positioning Pillars:**
  1. **Board Updates Itself From Real Work:** Connects specs, GitHub PRs, and Slack activity directly to ticket states so engineering teams skip Monday standup ticket-chasing.
  2. **Surface Slack Blockers Before the Sprint Slips:** Pulls stalled threads onto dedicated sprint-timeline and blocker-alert views so leads see slip risk at a glance.
  3. **Day-One Clarity Without Enterprise Bloat:** Focused strictly on sprint execution for 5–40 person teams—free up to 5 seats with one-click CSV/Linear/Jira import (demo offer) and zero week-long onboarding.
- **What We Are Not:**
  - Not a bloated enterprise tracker demanding a dedicated admin and complex workflow schemas.
  - Not an "everything app" packing 40 unused docs, chat, and HR modules into one cluttered workspace.
  - Not a manual PM checklist tool that goes stale as soon as engineers stop dragging cards.
  - Not abstract AI-agent hype promising hands-off magic instead of real sprint visibility.

## Target Audience (ICP)
- **Primary ICP:** Founders, Engineering Managers, and Product Leads at seed-to-Series-B startups (5–40 person product and engineering teams) frustrated by heavy enterprise trackers.
- **Desired Outcome:** Open one clean sprint board and know within seconds what is moving, what is blocked in Slack or GitHub, and whether the sprint will hit its target date—without pinging engineers for status updates.
- **Top Pains (in customer words):**
  - "Half our Monday standup is just asking people to update stale Jira tickets."
  - "Blockers hide inside Slack threads for three days before anyone notices."
  - "New hires take a week just to learn our project board workflow."
  - "We pay for 40 project-management features we never open, yet still can't tell at a glance if the sprint will slip."
  - "Switching tabs between docs, GitHub PRs, and tasks kills deep focus."
  - "I have to tap engineers on the shoulder just to find out whether a feature will actually ship this week."
- **Key Objections to Neutralize:**
  - Migrating an existing Jira or Linear backlog sounds painful.
  - Engineers might stop updating it, leaving the board stale in two weeks.
  - A lightweight tool might break down once the team grows past 20 people.
  - Adding another tool when the team already lives in GitHub, Slack, and docs feels like extra tab overhead.

## Competitor Whitespace
| Competitor | Their Angle | Cliché to Avoid | Gap We Own |
| :--- | :--- | :--- | :--- |
| **Jira (Atlassian)** | Enterprise agile standard ("Project Management for the AI Era") built to plan and orchestrate work at scale. | Sprawling workflow config screens, mandatory ticket-grooming rituals, and corporate "AI agents at scale" messaging. | Zero-admin sprint visibility for 5–40 person teams where live GitHub PRs and Slack blockers keep the board accurate automatically. |
| **Linear** | Fast, opinionated "product development system for teams and agents" unifying feedback, plans, code, and reviews. | Abstract "humans + agents" manifestos and dense issue lists that still make leads hunt for hidden sprint slip risk. | Instant sprint-health and Slack-blocker visibility in one scannable frosted-glass board built for both leads and founders. |
| **ClickUp** | "The everything app for work" / converged AI workspace replacing tasks, docs, chat, and wikis in one tool. | Feature-count flexing, noisy multi-module dashboards, and paying for 40 features a small team never opens. | Intentional restraint—keep GitHub, Slack, and specs where builders already work, and surface only live sprint state and blockers. |
| **Asana** | Cross-functional work management where humans and agents coordinate marketing, ops, and engineering workflows. | Generic horizontal collaboration aesthetics and manual PM status checkboxes disconnected from shipping code. | Builder-native sprint tracking driven directly by real engineering signals (specs, PRs, Slack blockers) rather than manual check-ins. |

## Voice & Visual Direction
- **Tone Traits:**
  - **Direct:** Lead with the concrete workflow pain in sentence one, never a vague mission statement.
  - **Builder-native:** Speak in real engineering artifacts (PRs, specs, Slack threads, sprint timelines) instead of corporate PM jargon.
  - **Calmly sharp:** Sound like a pragmatic engineering lead cutting process waste, never a loud SaaS hype thread.
  - **Proof-over-hype:** Show visible board states and concrete mechanisms rather than unverified speed or ROI percentages.
- **Say This / Never Say That:**

| Say This | Never Say That |
| :--- | :--- |
| "Your sprint board updates itself from GitHub PRs and specs." | "Revolutionary AI-powered magic for your workflow" |
| "Pull blockers out of buried Slack threads onto one live board." | "Seamless, game-changing team synergy" |
| "See whether the sprint will slip in one glance—no Monday ticket chase." | "Cutting-edge next-gen enterprise orchestration" |
| "Free for up to 5 seats—import from Jira, Linear, or CSV in one click." | "10x faster shipping and instant ROI" |
| "Keep GitHub and Slack; drop the 40 tracker features nobody opens." | "The all-in-one everything app for every department" |
| "Built for 5–40 person teams who ship code instead of grooming tickets." | "Trusted by 50,000+ high-growth teams" |

- **Visual Seeds (`client_provided`):**
  - **Palette:** Background `#090D16` (deep obsidian slate), Surface Glass `#131B2E` (translucent frosted glass card layer), Primary `#38BDF8` (electric sky cyan), Accent `#818CF8` (crisp indigo glow), Text `#F8FAFC` (crisp white) / `#94A3B8` (muted slate).
  - **Typography:** `Plus Jakarta Sans` (headlines), `Inter` (body copy), `JetBrains Mono` (sprint metrics & issue IDs).
  - **Aesthetic Vibe:** Clean frosted-glass SaaS UI cards over dark obsidian depth, subtle backdrop blur, crisp micro-transitions, and tactile UI sound design (clicks, whooshes, subtle status chimes).
  - **Provided Local Assets (`brands/pulseboard/assets/`):** `logo.png`, `app-board-overview.png`, `app-sprint-timeline.png`, `app-blocker-alerts.png`.

## Guardrails & Open Assumptions
- **Hard Guardrails:**
  - Never fabricate customer logos, testimonials, user counts, or unverified speed/ROI percentages (e.g., no "10x faster shipping" or "used by 50,000 teams").
  - Never copy wording, color palettes, layouts, or niche examples from competitor or reference videos.
  - Never claim autonomous AI magic or overstate unbuilt capabilities; anchor claims strictly to spec/PR/Slack sync and live blocker surfacing.
  - State only confirmed demo offer terms (free up to 5 seats; 14-day free trial with CSV/Linear/Jira import) and never invent paid tier prices.
  - Standard B2B SaaS software—no regulated disclaimers required; keep competitor contrasts factual.
- **Open Assumptions for Founder Sign-Off:**
  1. `https://pulseboard.app` and `@pulseboardapp` are pre-launch demo placeholders—confirm live destination URL and active social handles before publishing.
  2. Paid per-seat pricing beyond the 5-seat free tier is unspecified—confirm before mentioning any dollar figures.
  3. Exact spec-doc integrations (e.g., Notion, Google Docs, Markdown) and GitHub/Slack auto-sync triggers should be verified before deep product walkthrough scripts.
  4. One-click CSV/Linear/Jira import scope and 14-day trial terms are currently marked as a demo offer—confirm final launch terms.
  5. Confirm typography hierarchy (`Plus Jakarta Sans` headlines + `Inter` body + `JetBrains Mono` metrics/issue IDs).
  6. Confirm whether verified beta proof points or design-partner quotes will be provided before running paid campaigns.
