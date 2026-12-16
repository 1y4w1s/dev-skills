# Machine Terminal Orange

## 1. Header Metadata

- **Template ID**: `machine-terminal-orange`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: CRT-obsidian dark (`#000000` / `#1a1a1a` / `#232323`) with blazing Signal Orange (`#ff4d00`)
- **Motion Tier**: `canvas-ambient`
- **Best Fit**: Creative engineering studios, aerospace/robotics labs, developer hardware/firmware launches, telemetry-driven R&D portals, experimental digital foundries
- **Do Not Use For**: Soft lifestyle or wellness brands, pastel consumer e-commerce, long-form literary journals, high-key white minimalist galleries
- **Verified**: 2026-12-15 · Blind test on `FORGE-09` (orbital propulsion & cryogenic thruster lab)

## 2. Visual Invariants & Tokens

```css
:root {
  --bg-void: #000000;
  --bg-charcoal: #1a1a1a;
  --bg-panel: rgba(35, 35, 35, 0.58);
  --machine-base: #ff4d00;
  --machine-dim: rgb(153, 48, 0);
  --machine-border: rgba(255, 77, 0, 0.4);
  --brand-w1: #e6e6e6;
  --brand-w2: #c4c4c4;
  --ink-muted: #757575;
  --line-subtle: rgba(230, 230, 230, 0.14);
  --line-strong: rgba(230, 230, 230, 0.3);
  --font-sans: 'Geist', system-ui, sans-serif;
  --font-mono: 'Geist Mono', ui-monospace, monospace;
  --font-display: 'Instrument Serif', Georgia, serif;
}
```

- **CRT Scanline Veil**: Fixed full-screen overlay (`z-index: 50`, `pointer-events: none`) using `repeating-linear-gradient(rgba(0, 0, 0, 0.25) 0 1px, transparent 1px 3px)` to unify typography and WebGL/Canvas viewports under a physical terminal surface.
- **Typography Triad**: `Geist` (`400`/`500`) for structural UI and hero sans, `Geist Mono` (`11px–12px` uppercase, `letter-spacing: 0.12em–0.16em`) for machine telemetry and buttons, and a single italic serif (`Instrument Serif`) keyword in `#ff4d00` inside the hero headline.
- **Zero-Radius Discipline**: `0px` sharp corners on all grid cells, buttons, LEDs, and containers — never round pills or soft card shadows.

## 3. Layout & Component Grammar

- **Top Hazard Signal Strip**: `min-height: 36px` full-width `#ff4d00` band with `flex-wrap: wrap` so `#000000` monospace telemetry never truncates at `820px`/`390px` over the animated `-45deg` diagonal pattern (`diagonalPatternAnimation`).
- **Sticky Terminal Header**: `3-column` (`1fr auto 1fr`) `rgba(0, 0, 0, 0.88)` bar with `backdrop-filter: blur(12px)`, `8px` glowing `#ff4d00` status LED, stepped-flicker nav tabs, and solid `#ff4d00` CTA.
- **12-Column Architectural Hairline Grid**: Outer `max-width: 1480px` shell framed by `1px solid rgba(230, 230, 230, 0.14)` dividers:
  - **Hero Split (`7 : 5`)**: Left column holds kicker, `clamp(44px, 6.2vw, 92px)` tight-tracked headline (`line-height: 0.94`), and dual `#ff4d00` / charcoal CTAs; right column frames an interactive real-time 3D wireframe/vector viewport (`#ff4d00` thermal highlight + `#e6e6e6` structural ribs) with top/bottom monospace HUD bars.
  - **Edge-Masked Telemetry Marquee**: `#1a1a1a` band with `24px` left/right linear fade masks (`marquee-translate`) streaming live system metrics.
  - **3-Column Stage Matrix**: Equal `1fr` cells separated by `1px` hairlines with `2px` `#ff4d00` top active indicator and `2x2` monospace metric footers.

## 4. Motion & Interaction

- **Stepped Machine Cadence**: Use discrete CSS `steps()` timing instead of organic springs:
  - **Boot Shutter (`machine-reveal`)**: `1.1s steps(28, end)` vertical `#ff4d00` wipe on initial load.
  - **Phosphor Ignition (`machine-flicker`)**: `0.18s steps(3, end)` opacity snap on nav hover/active transitions.
  - **Double-Blink Focus (`actionable-blink`)**: `0.25s linear` `100% -> 35% -> 100%` terminal blink on primary button interaction.
- **Interactive 3D Wireframe Stage**: Pointer-tracked rotation (`lerp: 0.08`) and `ArrowLeft`/`ArrowRight`/`R` keyboard controls with a persistent `DRAG / ← → / R` HUD hint, real-time thermal vector toggle, ignition pulse boost, and synchronized stage selection across HUD, hazard strip, marquee, badges (`SELECTED`/`STANDBY`), and batch log modal.
- **`prefers-reduced-motion` Fallback**: Hides the boot shutter and halts diagonal hatch, marquee scroll, flicker, and wireframe auto-rotation while keeping click/stage switching intact.

## 5. Anti-Patterns (Hard Bans)

- **Never use rounded pill buttons (`border-radius: 999px`) or blurred drop shadows** — every module locks to `0px` architectural corners and `1px` hairlines.
- **Never introduce competing neon accents (cyan, purple, green)** alongside `#ff4d00` — keep the entire palette strictly `#000000`, `#1a1a1a`, `#e6e6e6`, and `#ff4d00`.
- **Never use smooth elastic/bounce easing** on terminal chrome — hover and boot states must feel mechanical (`steps()` or crisp linear/fast transitions).
- **Never leak internal layout jargon (`0PX GRID`) into visible footer copy** — pair illustrative telemetry with real public materials/process references (e.g., NIST, ASTM).

## 6. Blind-Test Prompt Skeleton

````
Build a CRT-obsidian dark (`#000000` / `#1a1a1a` / `rgba(35,35,35,0.58)`) machine-terminal flagship page for [BRAND], a [DOMAIN] organization:
- Palette & Chrome: Use Signal Orange (`#ff4d00`) as the sole accent against `#e6e6e6` technical silver, `0px` sharp corners, `1px solid rgba(230,230,230,0.14)` architectural hairlines, and a fixed `3px` repeating scanline veil.
- Top Bar & Header: Build a `36px` `#ff4d00` top signal bar with animated `-45deg` diagonal hazard hatching and a sticky `3-column` terminal header (`Geist` sans, `Geist Mono` uppercase tabs with `0.18s steps(3, end)` flicker, and `#ff4d00` CTA with double-blink hover).
- Hero & Telemetry: Create a `7:5` hero split pairing a tight `clamp(44px, 6.2vw, 92px)` headline (with one italic `Instrument Serif` keyword in `#ff4d00`) against an interactive pointer-tracked 3D wireframe Canvas viewport with `#ff4d00` thermal vectors, followed by an edge-masked `#1a1a1a` telemetry marquee.
- Stage Matrix & Reduced Motion: Add a `3-column` selectable stage matrix with `2px` `#ff4d00` active top bars, a `steps(28, end)` `#ff4d00` boot shutter reveal, and a `prefers-reduced-motion` fallback that disables scanline/boot/marquee/flicker animations while preserving stage selection.
````
