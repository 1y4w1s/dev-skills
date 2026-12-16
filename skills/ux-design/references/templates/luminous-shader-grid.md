# Template Card: `luminous-shader-grid`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: High-key `#ffffff` architectural grid + `#0a1026` deep midnight-indigo 3D globe band
- **Motion Tier**: `canvas-ambient` (WebGL Simplex-noise chromatic silk shader, rotating micro-segment dividers, and draggable 3D Fibonacci-sphere globe)
- **Best Fit**: Global infrastructure platforms, developer/API flagships, cloud/energy/logistics telemetry networks, and fintech/protocol systems
- **Do Not Use For**: Editorial long-form magazines, dark-only gaming/cyberpunk sites, or sparse static brochure pages
- **Verified**: `2026-12-15` · Live CSS/JS shader extraction (`SingleWave`, `WhimsyDivider`, 3D Fibonacci globe) + round-trip blind test (`meridian_grid.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --bg-page: #ffffff;
  --bg-subdued: #f7f9fc;
  --bg-midnight: #0a1026;
  --bg-midnight-elevated: #161741;
  --ink-solid: #0a2540;
  --ink-soft: #425466;
  --ink-quiet: #697386;
  --brand-600: #533afd;
  --brand-700: #4032c8;
  --brand-500: #665efd;
  --brand-300: #9a9afe;
  --brand-25: #f5f5ff;
  --spectrum-1: #533afd;
  --spectrum-2: #ee30fb;
  --spectrum-3: #00d4ff;
  --spectrum-4: #ffd601;
  --border-dashed: 1px dashed rgba(10, 37, 64, 0.13);
  --border-dashed-dark: 1px dashed rgba(255, 255, 255, 0.14);
  --shadow-widget: 0 16px 32px rgba(50, 50, 93, 0.12), 0 4px 10px rgba(10, 37, 64, 0.06);
  --accordion-duration: 0.36s;
  --accordion-ease: cubic-bezier(0.65, 0.05, 0.36, 1);
}
```

- **Typography**: Light-weight modernist display (`font-weight: 300`, `clamp(42px, 5.2vw, 68px)`, `line-height: 1.08–1.12`, `letter-spacing: -0.025em`) with geometric humanist sans (`Inter`, `SF Pro Display`), paired with `Source Code Pro` (`11px–13px`) for telemetry feeds and API snippets.
- **Continuous `1264px` Dashed Rail Grid**: Outer container `max-width: 1264px` framed by vertical `1px dashed` border rails and 4 internal subtle dashed column guides running continuously from header to footer (switching to white-alpha dashed rails inside the midnight band).

## 2. Layout & Component Grammar

1. **Hero + Full-Bleed WebGL Silk Shader (`SingleWave`)**: `7fr / 5fr` asymmetric split overlaying a live WebGL chromatic silk wave that dissolves cleanly into `#ffffff` on the left so light-weight typography retains maximum legibility, paired with a floating telemetry widget on the right.
2. **Interactive Rotating-Segment Section Dividers (`WhimsyDivider`)**: `84px–120px` hit-zone Canvas overlapping `margin-block: -42px..-60px` that rests as a crisp `1px` horizontal line and ripples via rotating `12px` micro-segments on cursor glide.
3. **Continuous 4-Column Chromatic KPI Band**: 4 equal columns whose giant stat numbers (`34px–52px`) share one continuous `270deg` gold → magenta → indigo linear-gradient via offset color stops per column.
4. **Chromatic Edge-Accent Modular Bento**: 3-column `#ffffff` cards (`border-radius: 12px`, `1px` hairline) crowned with `4px` multi-stop gradient top bars and dark syntax-highlighted API blocks.
5. **Deep Midnight-Indigo 3D Fibonacci Globe Band**: Full-bleed radial midnight-indigo band (`5fr / 7fr` split) hosting an interactive draggable 3D lattice globe with great-circle pulse arcs and 3D→2D projected telemetry pills.

## 3. Motion & Interaction

- **WebGL Simplex-Noise `SingleWave` Shader**: 3-octave 3D Simplex noise distorted by diagonal UV flow and damped mouse parallax (`lerp 0.04`), blended across 4 smoothly interpolated RGB spectrum stops with `smoothstep` left/vertical alpha dissolve into `#ffffff`; declare `precision highp float;` on both shader stages and assert `LINK_STATUS` after `linkProgram`.
- **Rotating Micro-Segment `WhimsyDivider`**: Row of overlapping `12px` line segments (`length = step * 1.35`). When settled (`angle === 0`), draws a crisp `1px` horizontal line and cancels `rAF`; on `pointermove`, segments within `150px` rotate smoothly with spring integration (`damping: 0.92`) and edge attenuation (`120px`).
- **Draggable 3D Fibonacci-Sphere Globe**: 2,200+ golden-spiral points with inertial drag rotation (`velY = velY * 0.96 + 0.0024 * 0.04`), keyboard rotation/reset (`tabindex="0"`, `ArrowLeft`/`ArrowRight`/`R` + `Reset View` button, never mislabeling an interactive canvas as static `role="img"`), measured-width clamped projected pins, auto-resetting copy feedback, and `prefers-reduced-motion: reduce` fallback.

## 4. Anti-Patterns (Hard Bans)

- **Visual Protagonist Budget (Max 2 Per Page)**: Never stack all four heavy mechanics on a sparse subpage; pick at most 2 protagonists unless building a full flagship overview.
- **Zero Divider Flicker & Zero Hard Edges**: Never hard-clip the WebGL wave against `#ffffff` or abruptly threshold-flip divider stroke colors; auto-stop `rAF` when segments settle.

## 5. Blind-Test Prompt Skeleton

````
Build a single-page flagship web application for [BRAND] in the [DOMAIN] domain using the `luminous-shader-grid` aesthetic:
- Palette & Type: #ffffff high-key canvas framed by a max-width 1264px continuous 1px dashed architectural rail grid, deep-navy #0a2540 ink, #533afd primary violet-indigo CTA, and a 4-stop luminous spectrum (#533afd, #ee30fb, #00d4ff, #ffd601); pair font-weight 300 geometric sans display headlines with Source Code Pro monospace telemetry.
- Hero & Dividers: Structure a 7fr/5fr hero over a smoothstep-dissolved WebGL Simplex-noise silk shader, rotating micro-segment WhimsyDivider horizontal section rules that settle to 1px and stop rAF when idle, and a 4-column KPI band sharing one continuous 270deg gradient across its numerals.
- Bento, Globe & Guardrails: Add a 3-column bento grid with 4px top gradient bars and a #0a1026 midnight-indigo band hosting a draggable 3D Fibonacci-sphere globe with 3D-to-2D projected callout pills; honor prefers-reduced-motion: reduce and ensure zero hard-clipped shader edges.
````
