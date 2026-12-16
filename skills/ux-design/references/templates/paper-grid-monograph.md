# Paper Grid Monograph

- **Template ID**: `paper-grid-monograph`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Warm Paper & Stark Black Ink (`#faf7f5` warm archival paper + `1px solid #000000` collapsed borders + `#000000` / `#ffffff` full inversion states)
- **Motion Tier**: `canvas-ambient` (6-point spring-chained liquid capsule `clip-path: polygon(...)` spotlight, forward-only 3D X-axis flip card, darkroom negative photo inversion, `grid-template-rows: 0fr -> 1fr` accordion)
- **Best Fit**: Chinese & bilingual AI research labs, architecture monographs, industrial/editorial studios, engineering manifestos, open-source labs
- **Do Not Use For**: Colorful consumer e-commerce, dark-only gaming promos, glassmorphism dashboards, multi-accent SaaS admin tables
- **Verified**: `2026-12-15` · blind-tested on contemporary architecture & material research monograph

## Visual Invariants & Tokens

```css
:root {
  --bg-paper: #faf7f5;
  --bg-secondary: #f5f0eb;
  --nav-height: 64px; /* 56px on <=768px */
  --max-width: 1440px;
  --grid-border: 1px solid #000000;
  --grid-title-width: 320px; /* 280px on <=1024px, 100% on <=768px */
  --ink-primary: #000000;
  --ink-body: #333333;
  --ink-muted: #666666;
  --ink-subtle: #999999;
  --font-serif: 'PT Serif', 'Noto Serif SC', Georgia, serif;
  --font-sans: 'Noto Sans SC', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: 'IBM Plex Mono', ui-monospace, monospace;
}
```

- **Typography Scale & Bilingual Pairing**: Serif prose (`PT Serif` / `Noto Serif SC`, `16px–20px`, `line-height: 1.9–2.0`) paired with geometric sans display & nav (`Noto Sans SC` `500`/`600`/`700`) and monospace indices (`01`, `02`, `03`).
  - Hero Title: `96px` (`72px` `<=1024px`, `56px` `<=768px`, `40px` `<=430px`), `font-weight: 700; letter-spacing: 0.02em`.
  - Section Display Header (`h2`): `64px` (`48px` → `40px` → `32px`), `font-weight: 700`.
  - Index Row Title (`h3`): `28px` (`24px` → `20px` → `18px`), `font-weight: 600; line-height: 1.3`.
- **Single-Line Collapsed Borders**: Structural blocks share `1px solid #000000` borders via `margin-top: -1px` so adjacent sections never stack into `2px` double borders. Zero border-radius on outer structural frames (`border-radius: 0`), reserving `12px` for dropdown panels, `3px` for the back manifesto card, and `999px` for detail-view pill buttons.

## Layout & Component Grammar

- **Frosted Paper Header**: `64px` sticky nav (`background: #faf7f5cc; backdrop-filter: blur(12px) saturate(180%); border-bottom: none`). Nav links reveal a `2.5px` `#000000` underline from `transform-origin: 0` (`scaleX(0)` → `scaleX(1)`, `0.3s`).
- **600px 3D Flip Hero & Subtle Pattern Backdrop**: Full-width `height: 600px; border: 1px solid #000` frame containing a 12-row typographic watermark (`52px`, `letter-spacing: 0.3em`, `color: #0000000d`, odd rows `margin-left: -2em`) softened by a center `radial-gradient(50% 45%, #faf7f5 0%, #faf7f500 100%)`, overlaid by an inverse `#000000` layer (`alt-title-layer`, `z-index: 10`, `pointer-events: none`).
- **3-Column Darkroom Showcase Strip**: `height: max(220px, min(22vw, 290px))`, separated by `1px solid #000` seams (`flex-direction: column` at `<=768px`).
  - Each card is a keyboard-focusable `<button>` hosting real high-craft photography (`object-fit: cover; filter: saturate(0.5)`) under a `#faf7f566` tint; in offline/single-file blind tests without external assets, synthesize procedural silver-halide halftone/architectural grain plates on `<canvas>` (responding to `invert() brightness(0.85)`)—never flat CSS gradient boxes or primitive geometric SVGs.
- **Indexed 3-Column Rows (`120px` / `1fr` / `120px`)**: Native `<button>` rows with left `120px` monospace index cell (`border-right: 1px solid #000`), center `<h3>` title+subtitle (`padding: 40px 48px`), right `120px` arrow cell (`border-left: 1px solid #000`, `32px` light arrow). Collapses side cells to `80px` (`<=1024px`), `60px` (`<=768px`), and `50px` (`<=430px`).
- **Monograph Detail Reader**: Clicking any showcase `<button>` or index `<button>` opens a `#faf7f5` bordered `<dialog>`/modal reader (`max-width: min(1040px, calc(100vw - 24px))`, `Escape` + close `<button>`) with `40px–52px` title, `999px` solid/outline pill actions, `1px solid #0000001a` divider, and `110px–120px` label + serif abstract/italic authors rows.

## Motion & Interaction

- **6-Point Spring-Chained Liquid Capsule Spotlight**:
  - Track 6 trailing points (`trailPoints[0..5]`) in `requestAnimationFrame` with progressive damping `ease = 0.7 - 0.04 * i`, compute velocity angle `atan2(head.y - tail.y, head.x - tail.x)` between `trailPoints[0]` and `trailPoints[5]`, sample 49 vertices per semicircle at radius `R = 220px` (98-vertex stadium polygon), and assign `clip-path: polygon(...)` to the inverse black Hero layer.
  - Keep a single semantic `<h1>` on the front face (decorative/`aria-hidden` duplicate on the inverse overlay; `<h2>` on the back manifesto); on `mouseleave`, fling target coordinates to `-400` or `width/height + 400` along the exit edge, and on coarse-pointer touchscreens (`<=768px`), provide a clean tap-to-flip `<button>` without clipped hover states.
- **Hover Tilt & Forward-Only 3D Flip**:
  - Hovering the bottom `80px` trigger `<button>` tilts the Hero frame (`perspective(1200px) rotateX(-2.5deg)`, `0.3s ease-out`); clicking increments `flipCount` and applies `rotateX(${-180 * flipCount}deg)` inside a `perspective: 1600px` container (`0.8s cubic-bezier(0.4, 0, 0.2, 1)`), keeping rotation forward-only.
  - Always toggle `pointer-events: none` and `inert` on the hidden face (`front` when flipped, `back` when unflipped) so the front layer never intercepts pointer clicks on the back return button and hidden controls never enter the Tab order.
- **Darkroom Negative Hover & Row Inversion**: Showcase cards transition on hover/focus (`0.45s`) to `filter: invert() brightness(0.85)` + `#000000a6` overlay + `#ffffff` typography. Index rows invert instantly (`0.2s`) to `#000000` background with `#ffffff` text and `translate(8px)` arrow shift.
- **Smooth Grid Accordion & Reduced Motion**: Expandable `<button aria-expanded>` rows use `display: grid; grid-template-rows: 0fr` transitioning to `1fr` (`0.4s cubic-bezier(0.22, 1, 0.36, 1)`). Honor `@media (prefers-reduced-motion: reduce)` in CSS and JS by disabling spring-capsule rAF and collapsing 3D flip/accordion transitions.

## Anti-Patterns (Hard Bans)

- Never approximate the Hero spotlight with a static `circle()` CSS mask; always implement the 6-point spring-chained capsule polygon so fast pointer motion stretches organically.
- Never use flat CSS gradient boxes or primitive geometric SVG placeholders inside the 3-column darkroom showcase cards—use real photography or procedural silver-halide/tonal `<canvas>` plates so the `saturate(0.5)` → `invert() brightness(0.85)` transition reads as editorial craft.
- Never build interactive triggers (hero flip, showcase cards, index rows, accordions) as non-focusable `<div>` elements or duplicate semantic `<h1>` tags.
- Never stack adjacent `1px` borders into `2px` seams; always collapse with `margin-top: -1px`.
- Never introduce neon gradients, drop shadows on structural grid cells, or rounded corners on the outer `1440px` wireframe.

## Blind-Test Prompt Skeleton

````
Design and build a standalone responsive monograph showcase page for [BRAND] in the [DOMAIN] domain using the paper-grid-monograph visual grammar:
- Ground & Type: Warm archival paper (#faf7f5) framed by 1px solid #000000 single-line collapsed borders (margin-top: -1px) across a 1440px max-width layout, pairing PT Serif/Noto Serif SC body prose with Noto Sans SC display headers (single semantic <h1> at 96px hero, 64px <h2> section titles, 28px <h3> index rows) and monospace indices.
- Header & 3D Flip Hero: Build a 64px frosted sticky header with 2.5px left-origin underline hover and a 600px 3D flip Hero with a 12-row watermark backdrop, a 6-point spring-chained liquid capsule clip-path polygon spotlight (R=220px, ease=0.7-0.04*i, smooth off-edge exit fling, aria-hidden inverse overlay) revealing an inverse black layer.
- Flip Trigger & Manifesto: Add a bottom 80px crack-zone <button> with perspective(1200px) rotateX(-2.5deg) hover tilt and forward-only rotateX(-180deg*count) 3D flip into a scrollable manifesto card (toggling pointer-events: none and inert on the hidden face).
- Darkroom Strip & Index: Build a 3-column darkroom showcase strip of native <button> cards (real photography or procedural high-craft silver-halide <canvas> plates—never flat CSS gradients) with saturate(0.5) to invert() brightness(0.85) hover, plus indexed 120px/1fr/120px native <button> rows collapsing cleanly to 50px side cells at 390px with black-white hover inversion and translate(8px) arrows.
- Archive, Reader & Reduced Motion: Include a grid-template-rows 0fr-to-1fr expandable archive list, an interactive monograph detail reader modal (Escape + close button), and CSS + JS prefers-reduced-motion: reduce fallbacks.
````
