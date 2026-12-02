---
name: ux-design
description: Visual and UX design decisions for web and desktop interfaces. Owns Surface Mode selection, Refinement vs Redesign, visual hierarchy, OKLCH/WCAG color and typography (including CJK), real visual assets, and AI-slop removal. Does NOT own frontend state machines, async race guards, or CSS/JS implementation mechanics (see skills/frontend/SKILL.md).
---

# UI / UX Design Skill

## Scope Boundary (Zero Overlap with `frontend`)
- **Owns**: Surface Mode, Refinement vs Redesign, visual hierarchy, color/contrast tokens, typography & CJK readability, real visual asset sourcing, anti-AI-slop rules.
- **Does NOT own**: component state flows, URL-as-state, `AbortController`, CSS/JS animation implementation, or gate CLI execution (handled by `skills/frontend/SKILL.md`).

## Conflict Precedence Stack (Canonical SSoT)
When two rules compete on the same surface, resolve strictly in this order:
1. **Accessibility & Functional Safety**:
   - WCAG AA contrast (`>=4.5:1` body, `>=3:1` large text/UI) and `prefers-reduced-motion`.
   - Touch hit targets: `>=44x44px` hard floor on mobile for all interactive controls (`a`/`button`/`input`; dense-table compact exception is desktop pointer only).
   - Zero **page-level** horizontal overflow (component-level `overflow-x: auto` scroll wrappers are explicitly allowed for wide tables, code blocks, or long unbreakable tokens).
2. **Surface Mode**: `Persuade` | `Operate` | `Read` | `Experience` (mutually exclusive per surface, not per company).
3. **Interaction Frequency Tier**: high-frequency keyboard/daily actions override decorative motion (`100+/day` = `0ms`).
4. **Visual Polish**: subtle depth, micro-feedback, and editorial craft.

## Mandatory Execution Order
1. **Pick Surface Mode & Style**: choose Surface Mode (`Persuade` / `Operate` / `Read` / `Experience`) and `Refinement` vs `Redesign`; for a new system or redesign pick style + 3 dials (`references/style-matrix.md`), and on flagship surfaces lock a 4-line **Aesthetic Direction Card** (`references/art-direction-and-iteration.md`) (skip both if inheriting an existing settled design system).
2. **Establish Hierarchy First**: define primary focal element, secondary support, and chrome suppression (Inverted-L chrome for `Operate`, single focal hero for `Persuade`, calm reading column for `Read`).
3. **Lock Visual Tokens**: derive surfaces from a minimal perceptual palette (OKLCH/LCH base + accent + contrast) and framework-native spacing scale (4px grid).
4. **Source Real Assets**: corporate/marketing surfaces require real product UI captures, verified photography, or purposeful diagrams—never synthetic gradient blobs or stock-looking AI hero fills.
5. **Anti-Slop & Mandatory Gates**: strip decorative badges/chartjunk, run >= 1 screenshot critique loop on flagship pages (`references/art-direction-and-iteration.md`), validate UX specs via `doc_gate.py check . --profile ux`, and for any HTML page **mandatorily** pass `python scripts/ui_gate.py check <html_file> --strict-unknown` + `python scripts/ui_runtime_probe.py <html_file> --format json --require-runtime` (`>=44x44px` mobile targets, exit `0`).

## Lazy-Loaded References (Load ONLY When Needed)
- `references/style-matrix.md` — load when recommending or selecting a visual style (`Business Kind × Surface Mode` gate, `Do Not Use For` matrix, and `variance`/`motion`/`density` dials).
- `references/art-direction-and-iteration.md` — load on flagship pages or redesigns to lock a 4-line Aesthetic Direction Card (reference anchor, color temperature, display voice, hero centerpiece) and run >= 1 real-screenshot critique pass.
- `references/surface-modes.md` — load when choosing Surface Mode (`Persuade`/`Operate`/`Read`/`Experience`), `Refinement` vs `Redesign`, or building `SM-01`–`SM-08`.
- `references/surface-modes-dark-and-editorial.md` — load when building or auditing `SM-09`–`SM-15` (analytics, AI/Diff, triage, experience, dark overlays, state matrices, mobile touch).
- `references/anti-slop.md` — load when auditing or designing marketing pages, dashboards, or cards to eliminate AI-slop tells and enforce real asset discipline.
- `references/color-and-type.md` — load when defining color tokens, dark/light themes, contrast budgets, or CJK/Latin typography scales.
