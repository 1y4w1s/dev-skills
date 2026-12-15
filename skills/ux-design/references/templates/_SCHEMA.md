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

## Ingestion & Verification Gate

1. **Live Extraction First**: Inspect live production HTML/CSS tokens and computed layout before writing a card; never guess tokens from screenshots alone.
2. **Brand-Neutral Distillation**: Strip all source identifiers and translate measurements into reusable design tokens and layout rules.
3. **Round-Trip Blind Test**: Generate a standalone page on an unrelated domain from the card's prompt skeleton, pass `check_web_app.py`, and visually inspect rendered screenshots before registering the card in `INDEX.md`.
