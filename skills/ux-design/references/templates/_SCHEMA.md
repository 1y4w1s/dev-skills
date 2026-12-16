# UI/UX Template Card Schema

Standard format for reverse-engineered `Tier 3` (`Persuade` / `Experience`) template cards stored in `skills/ux-design/references/templates/`.

## Directory & Naming Rules

- **Location**: `skills/ux-design/references/templates/`
- **Index**: `INDEX.md` lists every verified card with `Template ID`, `Best Fit`, `Palette & Polarity`, `Motion Tier`, and `Selection Signal`.
- **Card filename**: `<template-id>.md` in semantic `kebab-case` describing the visual grammar (e.g., `editorial-kinetic.md`). Never use source brand names or round/version suffixes (`-v1`, `-r2`).
- **Brand neutrality**: Zero source brand names, copy, product names, or URLs inside any card. Distill only structural, typographic, chromatic, and motion invariants.

## Required Card Sections

Every `<template-id>.md` card must contain these sections in order:

1. **Header Metadata** — `Template ID`, `Tier`, `Polarity`, `Motion Tier`, `Best Fit`, `Do Not Use For`, and `Verified` (date + blind-test domain).
2. **Visual Invariants & Tokens** — Exact CSS variables: palette hexes + state-flip triggers, font families + allowed/forbidden weights, fluid `vw`/`clamp()` type scale, 12-col grid gap, padding, border radii, and responsive breakpoints.
3. **Layout & Component Grammar** — Fixed header behavior, hero grid column spans, staggered/asymmetric showcase grid, pill CTA geometry + easing curve, and section rhythm.
4. **Motion & Interaction** — Primary motion tier (`canvas-ambient`, `scroll-choreographed`, `static-editorial`), hover/scroll mechanics, and `prefers-reduced-motion` fallback.
5. **Anti-Patterns (Hard Bans)** — Concrete violations that break the aesthetic (e.g., forbidden font weights, dense card grids, unprompted drop shadows).
6. **Blind-Test Prompt Skeleton** — A paste-ready prompt fenced in four backticks (` ```` `) with `[BRAND]`, `[DOMAIN]`, and `[PRIMARY_ACCENT]` placeholders; one logical instruction per line (no hard-wrapping).

## Delivery & Single-File Fallback Invariants

Every page generated from a template card must satisfy these baseline invariants alongside the card's visual grammar:

- **Zero Dead Controls & Code-Synced Copy**: Every visible CTA, tab, toggle, or clickable row must bind a real state transition (or be omitted); never render `LIVE` badges over empty panels or hardcode particle/node/camera counts that contradict runtime code constants.
- **390px Mobile Layout & Touch Parity**: Collapse desktop grids, display scales, and fixed HUD chrome cleanly at `<=430px` (`390×844` viewport) with zero horizontal overflow, zero element overlap/clipping, and touch/tap equivalents for wheel or pointer-hover stages.
- **Semantic & Keyboard Floor**: Exactly one semantic `<h1>` per page, native `<button>`/`<a>` for interactive controls (never clickable `<div>` with zero buttons), visible `:focus-visible` states, `Enter`/`Space`/`Escape` keyboard handling, focus trapping (`Tab`/`Shift+Tab` + background `inert`) on all `aria-modal="true"` dialogs, and both CSS and JS `prefers-reduced-motion: reduce` fallbacks.
- **No Stationary Clip/Dim & Honest UI Copy**:
  - Scroll-driven `animation-timeline: view()` effects must only animate decorative rules, progress bars, or visual panels—never leave readable text clipped (`clip-path`) or dimmed (`opacity < 1`) at stationary scroll positions.
  - Never leak internal QA/implementation jargon (`NATIVE ACTIVE`, `VERIFIED`, `ARCHETYPE`) into visible UI, and never silently fall back on unmatched user input or change only a header label without updating linked content.
- **Explicit Single-File Fallback**: Cards centered on WebGL2 or real photography must define a faithful standalone-HTML fallback (e.g., procedural WebGL2 shaders or procedural high-craft halftone/grain canvas plates) so offline blind tests never degrade into flat CSS gradient rectangles or mismatched 2D stubs.

## Ingestion & Verification Gate

1. **Live Extraction First**: Inspect live production HTML/CSS tokens and computed layout before writing a card; never guess tokens from screenshots alone.
2. **Brand-Neutral Distillation**: Strip all source identifiers and translate measurements into reusable design tokens and layout rules.
3. **Independent Round-Trip Blind Test**: Generate a standalone page on a **fresh unrelated domain and brand** distinct from both the source vertical and any prior `Verified` exemplar, pass `check_web_app.py`, verify 1440px and 390px layouts plus live interactive states, and visually inspect rendered screenshots before registering the card in `INDEX.md`.
