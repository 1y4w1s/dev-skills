---
name: ux-design
description: Visual and UX design decisions: Tier 0-3 routing, Surface Mode, Refinement vs Redesign, visual presets, OKLCH/WCAG, CJK typography, and anti-slop. State/CSS mechanics belong to skills/frontend/SKILL.md.
---

# UI / UX Design Skill

## Scope Boundary
- **Owns**: Tier 0-3 situation routing, Surface Mode, Refinement vs Redesign, visual presets, hierarchy, color/contrast tokens, CJK readability, real assets, anti-AI-slop.
- **Does NOT own**: state flows, URL-as-state, `AbortController`, CSS/JS mechanics, or gate CLIs (`skills/frontend/SKILL.md`).

## Tier 0-3 Situation Routing (Never Over-Engineer)
- **Tier 0 · Localized Edit / Bug Fix**: Enforce hard floor only (WCAG AA contrast, `>=44x44px` hit targets, zero overflow); **skip** presets, `DESIGN.md`, Hero screenshot critique, and `doc_gate --profile ux`.
- **Tier 1R · Brownfield Reshape**: Authorized overhaul on existing code: run Tier 3 pipeline (`art-direction-and-iteration.md`, exemplar) in vertical slices; keep business/API guards, ban island routes.
- **Tier 1 · Brownfield / Existing Design System**: Read existing `DESIGN.md`, `tailwind.config.*`, or CSS custom properties first; stay in `Refinement` mode (`polish`/`bolder`/`quieter`/`extract`), preserve tokens, and skip `visual-presets.md`.
- **Tier 2 · Greenfield `Operate` / `Read` (Dashboards, Tools, Docs)**: Pick a restrained functional preset (`references/visual-presets.md`), enforce `tabular-nums` + `0ms` high-frequency motion, and verify with `ui_runtime_probe.py --interact --stress`; **skip** Hero photography and decorative motion.
- **Tier 3 · Greenfield/Redesign `Persuade` / `Experience`**: Run one-shot pipeline: `visual-presets.md` + inspect 1 matching `examples/tier3-*/index.html` exemplar (if present) -> auto-write `DESIGN.md`/`:root` tokens -> real captures, CC0 photos, or procedural instrument -> **Hero-First Cold Gate** (`references/art-direction-and-iteration.md`) -> `ui_gate.py` + `ui_runtime_probe.py --interact --stress --require-runtime`.

## Conflict Precedence Stack (SSoT)
1. **Accessibility & Safety**: WCAG AA (`>=4.5:1` body, `>=3:1` UI), `prefers-reduced-motion`, mobile hit targets `>=44x44px`, zero page-level horizontal overflow (`overflow-x: auto` wrappers allowed for wide tables/code).
2. **Surface Mode**: `Persuade` | `Operate` | `Read` | `Experience` (mutually exclusive per surface).
3. **Interaction Frequency Tier**: `100+/day` actions = `0ms` decorative motion.
4. **Visual Polish**: subtle depth and editorial craft.

## Refinement Verbs & Execution Order
- **Verbs**: `polish` (spacing/alignment/contrast pass), `bolder` (stronger scale tension & focal contrast), `quieter` (strip chrome/noise), `extract` (distill existing CSS into `DESIGN.md` tokens). Never mix `Refinement` with `Redesign`.
- **Order**: (1) Classify Tier 0-3 + Surface Mode -> (2) Lock preset/tokens (`DESIGN.md`) -> (3) Establish hierarchy & real assets -> (4) Run `ui_gate.py` + `ui_runtime_probe.py` (and `doc_gate.py --profile ux` only when `docs/INDEX.md` or a formal UX spec exists).

## Lazy-Loaded References
- `references/visual-presets.md` — 8 OKLCH/type presets, `examples/tier3-*` exemplar map, auto-`DESIGN.md` contract.
- `references/style-matrix.md` — `Business Kind x Surface Mode`, `Do Not Use For`, `variance`/`motion`/`density` dials.
- `references/art-direction-and-iteration.md` — 4-line Aesthetic Direction Card, Hero-First Cold Gate, screenshot critique.
- `references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — `SM-01`–`SM-15`.
- `references/anti-slop.md` — anti-slop & real asset discipline.
- `references/color-and-type.md` — color tokens, contrast budgets, CJK scales.
- `references/agent-ui-patterns.md` — streaming, scroll-lock, HITL cards.
