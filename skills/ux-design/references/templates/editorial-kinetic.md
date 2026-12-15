# Template: `editorial-kinetic`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Cool Off-White Kinetic Studio & Scroll State-Flip (`#f0f1fa Off-White + Single Unified WebGL2 Sculptural Fluid Backdrop + Zero-Bold Scale + Electric Cobalt State-Flip`).
- **Best Fit**: Creative studios, architectural acoustics, industrial design, spatial audio, and flagship brand showcases.
- **Anti-Fit**: Dense SaaS dashboards, data-heavy tables, multi-column e-commerce catalogs, or CRUD tools.
- **Motion Tier**: `canvas-ambient` (one unified fixed WebGL2 iridescent-cobalt fluid ribbon behind the page, `1.08em` vertical title lifts, and `cubic-bezier(0.35, 0, 0, 1)` scroll-driven cobalt state-flip).

## 2. Design Tokens (Verified Property-Level)

### Cool Off-White & Electric Cobalt State-Flip

| Token | Value | Role |
|---|---|---|
| `--color-off-white` | `#f0f1fa` | Primary cool daylight canvas |
| `--color-dark-white` | `#e4e6ef` | Secondary recessed surface |
| `--color-white` | `#ffffff` | Inverted state-flip foreground ink |
| `--color-black` | `#000000` | Primary editorial ink & resting CTA fill |
| `--color-blue` / `--header-color` | `#1a2ffb` / `#0016ec` | Electric cobalt full-bleed state-flip & italic accent |
| `--color-grey-blue` | `#2b2e3a` | Deep slate showcase card ground |

### Zero-Bold Scale & Grid Geometry

- **Primary Sans**: `'Aeonik', 'Space Grotesk', system-ui, sans-serif` — weights `400`, `500`, `400 italic` ONLY (**strictly zero `700` bold**).
- **Mono Metadata**: `'IBM Plex Mono', monospace` (`400`, `500`), `clamp(11px, 0.9vw, 14px)` uppercase.
- **Fluid Scale**: Hero statement `2.75vw` (`min 24px`, `line-height: 1.08`); showcase title `3vw` (`min 24px`) inside `1.08em` `overflow: hidden` mask; flip-band display `7.8vw` (`line-height: 0.94`, `letter-spacing: -0.025em`).
- **12-Column Grid**: `--grid-gap: 2vw` (mobile `4vw`), `--base-padding-x: max(5vw, 40px)`, `--base-padding-y: clamp(30px, 4vw, 50px)`, `--global-border-radius: 20px` (cards `15px`, mobile `10px`).

## 3. Structural Rhythm & Layout Geometry

1. **Single Unified Fixed WebGL2 Canvas (`#canvas`)**: `position: fixed; inset: 0; pointer-events: none` smoothly blending between daylight silver-cobalt (`0.0`) and full-bleed cobalt (`1.0`).
2. **Minimalist Fixed Header**: Single-row wordmark left + one `3.2em`-tall `6.25em`-radius pill CTA right (`6px` dot expands on hover).
3. **Asymmetric 12-Col Hero**: Hero statement at `grid-column: 4 / span 6` with generous negative space over the fluid backdrop.
4. **Staggered 2-Up Showcase (`span 6`) + Cobalt State-Flip Band**: `65%` aspect architectural cards with `margin-top: 6em` even-column stagger and `text-shadow` line-mask title lifts, leading into an `80vh` `#1a2ffb` scroll-triggered state-flip band.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Scroll-Triggered Cobalt State-Flip (`uBlue`)**: Smoothly lerp `uBlue` (`0 -> 1`) when the flip band enters viewport center while `html.is-blue-bg` flips background, header ink, and pill contrast in sync.
- **Reduced Motion**: Honor `prefers-reduced-motion: reduce` by freezing WebGL motion and disabling transform transitions.

## 5. Visual Asset & Craft Guardrails

- **One Visual Protagonist Only**: Keep showcase cards clean (photography or calm architectural geometry)—never stack competing animated canvases inside cards on top of the full-screen WebGL backdrop.
- **No `font-weight: 700+` & Zero Dense Grids**: Visual authority comes strictly from `2.75vw–7.8vw` scale contrast and `400`/`500` weights across a maximum of 2 showcase columns.
