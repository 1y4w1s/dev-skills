---
name: ux-design
description: Visual and UX design decisions: Surface Mode, Refinement vs Redesign, hierarchy, OKLCH/WCAG color and CJK typography, real visual assets, and anti-slop. State/CSS mechanics belong to skills/frontend/SKILL.md.
---

# UI / UX Design Skill

## Scope Boundary
- **Owns**: Surface Mode, Refinement vs Redesign, hierarchy, color/contrast tokens, CJK readability, real visual assets, anti-AI-slop.
- **Does NOT own**: state flows, URL-as-state, `AbortController`, CSS/JS mechanics, or gate CLIs (`skills/frontend/SKILL.md`).

## Conflict Precedence Stack (SSoT)
1. **Accessibility & Safety**: WCAG AA (`>=4.5:1` body, `>=3:1` UI), `prefers-reduced-motion`, mobile hit targets `>=44x44px` (`a`/`button`/`input`), zero page-level horizontal overflow (`overflow-x: auto` wrappers allowed for wide tables/code).
2. **Surface Mode**: `Persuade` | `Operate` | `Read` | `Experience` (mutually exclusive per surface).
3. **Interaction Frequency Tier**: `100+/day` actions = `0ms` decorative motion.
4. **Visual Polish**: subtle depth and editorial craft.

## Mandatory Execution Order
1. **Pick Surface Mode & Style**: choose `Persuade`/`Operate`/`Read`/`Experience` and `Refinement` vs `Redesign`; new/redesign systems pick style + 3 dials (`references/style-matrix.md`) and lock a 4-line **Aesthetic Direction Card** (`references/art-direction-and-iteration.md`).
2. **Establish Hierarchy**: primary focal element, secondary support, chrome suppression (Inverted-L for `Operate`, single hero for `Persuade`, calm column for `Read`).
3. **Lock Visual Tokens**: minimal OKLCH/LCH palette + 4px spacing grid.
4. **Source Real Assets**: real product UI captures, verified photos, or purposeful diagrams—no synthetic gradient blobs.
5. **Anti-Slop & Gates**: >=1 screenshot critique pass (`references/art-direction-and-iteration.md`), UX specs via `doc_gate.py check . --profile ux`, HTML pages via `python scripts/ui_gate.py check <html_file> --strict-unknown` + `python scripts/ui_runtime_probe.py <html_file> --format json --require-runtime` (exit `0`).

## Lazy-Loaded References
- `references/style-matrix.md` — `Business Kind x Surface Mode`, `Do Not Use For`, `variance`/`motion`/`density` dials.
- `references/art-direction-and-iteration.md` — 4-line Aesthetic Direction Card and screenshot critique pass.
- `references/surface-modes.md` — Surface Mode selection, `Refinement` vs `Redesign`, `SM-01`–`SM-08`.
- `references/surface-modes-dark-and-editorial.md` — `SM-09`–`SM-15` (analytics, AI/Diff, triage, dark overlays, touch).
- `references/anti-slop.md` — eliminate AI-slop tells and enforce real asset discipline.
- `references/color-and-type.md` — color tokens, dark/light themes, contrast budgets, CJK scales.
