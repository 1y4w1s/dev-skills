---
name: ux-design
description: "Visual and UX design decisions: Tier 0-3 routing, Surface Mode, Refinement vs Redesign, visual presets, OKLCH/WCAG, CJK typography, and anti-slop. State/CSS mechanics belong to skills/frontend/SKILL.md."
---

# UI / UX Design Skill

## Scope Boundary
- **Owns**: Tier 0-3 situation routing, Surface Mode, Refinement vs Redesign, visual presets, hierarchy, color/contrast tokens, CJK readability, real assets, anti-AI-slop.
- **Does NOT own**: state flows, URL-as-state, `AbortController`, CSS/JS mechanics, or gate CLIs (`skills/frontend/SKILL.md`).

## Tier 0-3 Routing
- **Tier 0 · Localized Edit / Bug Fix**: hard floor only (WCAG AA, `>=44x44px`, zero overflow); **skip** presets, `DESIGN.md`, Hero critique, `doc_gate --profile ux`.
- **Tier 1R · Brownfield Reshape**: follow `references/art-direction-and-iteration.md` §4 (Anti-Anchoring, Design Dials, Subject-Swap, Layer 2 snapshot).
- **Tier 1 · Existing Design System**: read `DESIGN.md`/`tailwind.config.*`/CSS vars first; keep polarity/tokens in `Refinement` (`polish`/`bolder`/`quieter`/`extract`); workbenches anchor on `Warm Paper Ops` (`references/visual-presets.md`).
- **Tier 2 · Greenfield `Operate` / `Read`**: restrained preset (`references/visual-presets.md`), `tabular-nums` + `0ms` high-freq motion, verify via `ui_runtime_probe.py --interact --stress`; **skip** Hero photos.
- **Tier 3 · Greenfield/Redesign `Persuade` / `Experience`**: anchor on 1 reference or Hero preview for Owner sign-off first; then `visual-presets.md` + `examples/tier3-*` -> `DESIGN.md`/`:root` -> real assets -> `ui_gate.py` + `ui_runtime_probe.py --interact --stress --require-runtime`.

## Conflict Precedence Stack (SSoT)
1. **Accessibility & Delivery Floor**: WCAG AA (`>=4.5:1` body, `>=3:1` UI), `prefers-reduced-motion`, native `<button>`/`<h1>`, `>=44x44px` hit targets, zero `390px` overflow/collision, zero dead CTAs, and code-synced telemetry copy.
2. **Surface Mode**: `Persuade` | `Operate` | `Read` | `Experience` (mutually exclusive).
3. **Frequency Tier**: `100+/day` actions = `0ms` decorative motion.
4. **Visual Polish**: subtle depth and editorial craft.

## Refinement Verbs & Execution Order
- **Verbs**: `polish` (spacing/contrast), `bolder` (scale tension), `quieter` (strip chrome), `extract` (distill tokens). Never mix `Refinement` with `Redesign`.
- **Experiment Discipline**: treat single-line taste praise as a clue only (validate via blind/A-B test); before redesigning, decide if layout form changes, lock invariants (brand/logo/type/skeleton), and vary **1** dimension per round.
- **External Research**: cite actually visited URLs/titles; if fetches fail, mark `NOT_RESEARCHED` and pivot to docs/help paths instead of inventing findings.
- **Order**: (0) If `Tier 1R/2/3`, lock Global Root (`style-matrix.md` §0); `Tier 0` skips to (4) -> (1) Archetype -> (2) `DESIGN.md` & dials -> (3) Hierarchy & assets -> (4) `ui_gate.py` + `ui_runtime_probe.py` (`doc_gate --profile ux` if `docs/INDEX.md` exists).

## Lazy-Loaded References
- `references/visual-presets.md` — 8 OKLCH/type presets, `examples/tier3-*`, auto-`DESIGN.md`.
- `references/style-matrix.md` — `Business Kind x Surface Mode`, `Do Not Use For`, dials.
- `references/art-direction-and-iteration.md` — Aesthetic Direction Card, Hero Cold Gate, critique.
- `references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — `SM-01`–`SM-15`.
- `references/anti-slop.md` — anti-slop, EN/ZH copy, real assets.
- `references/data-viz-and-icons.md` — 0-emoji linear icons, charts.
- `references/color-and-type.md` — color tokens, contrast, CJK scales.
- `references/agent-ui-patterns.md` — streaming, scroll-lock, HITL.
- `references/templates/INDEX.md` — reverse-engineered site template cards & schema.
