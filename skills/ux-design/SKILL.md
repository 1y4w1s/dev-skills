---
name: ux-design
description: "Visual and UX design decisions: Tier 0-3 routing, Surface Mode, Refinement vs Redesign, visual presets, OKLCH/WCAG, CJK typography, and anti-slop. State/CSS mechanics belong to skills/frontend/SKILL.md."
---

# UI / UX Design Skill

## Scope Boundary
- **Owns**: Tier 0-3 situation routing, Surface Mode, Refinement vs Redesign, visual presets, hierarchy, color/contrast tokens, CJK readability, real assets, anti-AI-slop.
- **Does NOT own**: state flows, URL-as-state, `AbortController`, CSS/JS mechanics, or gate CLIs (`skills/frontend/SKILL.md`).

## Tier 0-3 Situation Routing (Never Over-Engineer)
- **Tier 0 · Localized Edit / Bug Fix**: hard floor only (WCAG AA contrast, `>=44x44px` targets, zero overflow); **skip** presets, `DESIGN.md`, Hero critique, `doc_gate --profile ux`.
- **Tier 1R · Brownfield Reshape**: follow `references/art-direction-and-iteration.md` §4 (Anti-Anchoring, Design Dials, Subject-Swap, Layer 2 snapshot).
- **Tier 1 · Existing Design System (Silent Floor)**: read `DESIGN.md`/`tailwind.config.*`/CSS vars first; preserve existing visual matrix, light/dark polarity, and design tokens (dark stays dark, light stays light; forbid inventing unrequested style terms or flipping theme), stay in `Refinement` (`polish`/`bolder`/`quieter`/`extract`), skip `visual-presets.md`.
- **Tier 2 · Greenfield `Operate` / `Read`**: restrained preset (`references/visual-presets.md`), `tabular-nums` + `0ms` high-freq motion, verify with `ui_runtime_probe.py --interact --stress`; **skip** Hero photos.
- **Tier 3 · Greenfield/Redesign `Persuade` / `Experience`**: anchor on 1 user reference or present a 1-screen Hero/wireframe preview for quick Owner sign-off before full build-out; then `visual-presets.md` + `examples/tier3-*` -> `DESIGN.md`/`:root` -> real assets -> `ui_gate.py` + `ui_runtime_probe.py --interact --stress --require-runtime`.

## Conflict Precedence Stack (SSoT)
1. **Accessibility & Safety**: WCAG AA (`>=4.5:1` body, `>=3:1` UI), `prefers-reduced-motion`, hit targets `>=44x44px`, zero page overflow (`overflow-x: auto` wrappers OK for wide tables/code).
2. **Surface Mode**: `Persuade` | `Operate` | `Read` | `Experience` (mutually exclusive).
3. **Frequency Tier**: `100+/day` actions = `0ms` decorative motion.
4. **Visual Polish**: subtle depth and editorial craft.

## Workspace & Layout Guardrails
- **Long-Running Workspaces**: show real multi-stage progress, observed duration range, and completion cues when backgrounded (where applicable); never fake/linear progress bars.
- **Form, Card & Long-Form Consistency**: keep card heights, field alignment, and prose line lengths consistent across breakpoints (`min-width: 0; overflow-wrap: anywhere` where needed); keep primary actions visible in half-screen viewports without `hover_layout_shift` or `halfscreen_action_evaporated`.

## Refinement Verbs & Execution Order
- **Verbs**: `polish` (spacing/contrast), `bolder` (scale tension), `quieter` (strip chrome), `extract` (distill tokens). Never mix `Refinement` with `Redesign`.
- **Order**: (0) If `Tier 1R/2/3`, lock Global Root (`style-matrix.md` §0); `Tier 0` skips to (4) -> (1) Archetype -> (2) `DESIGN.md` & dials -> (3) Hierarchy & assets -> (4) `ui_gate.py` + `ui_runtime_probe.py` (`doc_gate --profile ux` if `docs/INDEX.md` exists).

## Lazy-Loaded References
- `references/visual-presets.md` — 8 OKLCH/type presets, `examples/tier3-*` exemplar map, auto-`DESIGN.md` contract.
- `references/style-matrix.md` — `Business Kind x Surface Mode`, `Do Not Use For`, `variance`/`motion`/`density` dials.
- `references/art-direction-and-iteration.md` — 4-line Aesthetic Direction Card, Hero-First Cold Gate, screenshot critique.
- `references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — `SM-01`–`SM-15`.
- `references/anti-slop.md` — anti-slop & real asset discipline.
- `references/color-and-type.md` — color tokens, contrast budgets, CJK scales.
- `references/agent-ui-patterns.md` — streaming, scroll-lock, HITL cards.
