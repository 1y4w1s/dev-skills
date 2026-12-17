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

- **Zero Dead Controls & Code-Synced Copy**:
  - Every visible CTA, tab, toggle, or clickable row must bind a real state transition (or be omitted); never render `LIVE` badges over empty panels or hardcode particle/node/camera counts that contradict runtime code constants.
  - Ensure `Reset View` controls reset all active visual states (rotation, zoom, and exploded/expanded offsets) together so `prefers-reduced-motion` clicks always produce immediate state and visual feedback.
- **390px Mobile Layout & Touch Parity**: Collapse desktop grids, display scales, and fixed HUD chrome cleanly at `<=430px` (`390×844` viewport) with zero horizontal overflow, zero element overlap/clipping, and touch/tap equivalents for wheel or pointer-hover stages.
- **Semantic & Keyboard Floor**:
  - Require one semantic `<h1>`, native `<button>`/`<a>` controls (never clickable `<div>`), visible `:focus-visible` states, `Enter`/`Space`/`Escape` handling, and `Tab`/`Shift+Tab` focus trapping on `aria-modal="true"` dialogs.
  - Set both `inert` and `visibility: hidden` on closed modals/drawers, and set `inert` on background landmarks (`<header>`, `<main>`, `<footer>`) while open; use `visibility 0s linear 0s` on open (delaying `visibility` only on close) and verify focus under **both** normal motion and `prefers-reduced-motion: reduce`.
  - Under `@media (prefers-reduced-motion: reduce)`, set `transition: none !important; animation: none !important;` and force a synchronous reflow (`void el.offsetWidth`) before calling `.focus()` on open dialogs so delayed `visibility` transitions never drop focus to `document.body`.
  - Give horizontally or vertically scrollable regions (e.g., mobile `<pre>` code blocks and dynamic overflow logs) `tabindex="0"`, `role="region"`/`role="tabpanel"`/`role="log"`, and an `aria-label` to prevent `scrollable-region-focusable`; size `.skip-link` and all interactive targets `>=44px`.
  - Wire `role="tablist"` controls with `aria-controls`, `aria-selected`, `role="tabpanel"`, roving `tabindex`, and `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard switching.
  - Wire command palettes as `role="combobox"` inputs controlling a `role="listbox"` container with direct `button[role="option"]` children (never intermediate `<li>` wrappers) and synced `aria-activedescendant`.
  - Pair gradient-text headlines (`background-clip: text; color: transparent`) with `@media (forced-colors: active)` solid `CanvasText` fallbacks so high-contrast modes remain legible.
- **Sticky Header Scrim & Scrolled Contrast**: Sticky or theme-flipping headers must carry a translucent backdrop scrim (`>=4.5:1` contrast across all scrolled section anchors, verified beyond `y=0`) so scrolling copy never bleeds through.
- **No Stationary Clip/Dim & Honest UI Copy**:
  - Scroll-driven `animation-timeline: view()` effects must only animate decorative rules, progress bars, or visual panels—never leave readable text clipped (`clip-path`) or dimmed (`opacity < 1`) at stationary scroll positions.
  - Never leak internal QA/implementation jargon (`NATIVE ACTIVE`, `VERIFIED`, `ARCHETYPE`) into visible UI, keep filter counts synced with every visible item (including featured cards), and disclose illustrative/modeled figures upfront near hero/KPI readouts rather than only in the footer.
  - Separate renderer metadata (WebGL2 counts, camera FOV, synthesized audio, illustrative model assumptions) from domain telemetry into a labeled footnote with verifiable reference links, and clamp near-zero signed floats (`|n| < 0.005 ? 0 : n`) to prevent `-0.00` readouts.
  - Sync all ambient telemetry strips, badges, and modal field labels dynamically with the active stage or product line (never leave placeholder labels like `Metric A/B`, internal layout jargon like `0PX GRID`, or stale values); wrap signal strips cleanly across `820px`/`390px` viewports and label sample research feeds as illustrative with external standard links.
- **Explicit Single-File Fallback & WebGL2 Shader Gate**:
  - Cards centered on WebGL2 or real photography must define a faithful standalone-HTML fallback (e.g., procedural WebGL2 shaders or procedural halftone/grain canvas plates) so offline blind tests never degrade into flat CSS gradients or mismatched 2D stubs.
  - Every WebGL2 GLSL ES 3.00 vertex/fragment shader pair must declare matching explicit precision (`precision highp float;` on both stages) and assert `gl.getProgramParameter(prog, gl.LINK_STATUS)` after `linkProgram` so uniform precision mismatches never silently fail.

## Ingestion & Verification Gate

1. **Live Extraction First**: Inspect live production HTML/CSS tokens and computed layout before writing a card; never guess tokens from screenshots alone.
2. **Brand-Neutral Distillation**: Strip all source identifiers and translate measurements into reusable design tokens and layout rules.
3. **Independent Round-Trip Blind Test**: Generate a standalone page on a **fresh unrelated domain and brand** distinct from both the source vertical and any prior `Verified` exemplar, pass `check_web_app.py`, verify 1440px and 390px layouts plus live interactive states, and visually inspect rendered screenshots before registering the card in `INDEX.md`.
