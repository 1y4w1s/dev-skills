# Template: `olive-lime-telemetry`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Kinetic Olive-Lime Tactical Telemetry (`Deep Olive Ground + Electric Neon Lime Accent + Condensed/Script Typography Contrast + Elliptical Clip-Path Reveals`).
- **Best Fit**: Motorsport & aerospace telemetry flagships, autonomous robotics/drone labs, performance wearables, athletic/endurance portals, and high-energy kinetic brand worlds.
- **Anti-Fit**: Calm archival galleries, dense enterprise tables, or minimalist monochrome legal/documentation sites.
- **Motion Tier**: `canvas-ambient` (fluid `1728px`-anchored viewport scaling, smooth damped 3D topographic contour & wireframe canvas, `cubic-bezier(0.65, 0.05, 0, 1)` `0.75s` elliptical `clip-path` reveals, and dual-line `text-shadow` split-text button lifts).

## 2. Design Tokens (Verified Property-Level)

### Olive-Slate Ground, Electric Lime & Warm Bone Contrast

| Token | Value | Role |
|---|---|---|
| `--color--dark-green` | `#282c20` | Primary deep olive-slate canvas |
| `--color--lime` | `#d2ff00` | Electric neon lime primary CTA, selection & high-impact footer |
| `--color--lime-off` | `#b2c73a` | Muted olive-lime for italic serif/script hero keywords |
| `--color--white` / `--color--cream` | `#f4f4ed` / `#efefe5` | High-key warm bone & cream contrast bands |
| `--color--black` | `#111112` | Deep obsidian ink & HUD glass base |
| `--color--dark-green-tint-1` / `-2` | `#3b3c38` / `#535450` | Elevated olive card surfaces & secondary contrast ink |
| `--color--green-off-white-1` / `-2` | `#dde1d2` / `#b4b8a5` | Subdued sage metadata & secondary editorial keywords |
| `--color--orange` | `#ff6b00` | Live telemetry status indicator dot |

### Fluid Viewport Scale & Condensed/Script Typography Pair

- **Fluid Root Scaling (`1728px` Reference)**: `--fluid-container: clamp(992px, 100vw, 1920px); --fluid-font: calc(var(--fluid-container) / 1728 * 16);` (`html { font-size: var(--fluid-font); }`).
- **Variable Condensed Sans + Heavy Italic Serif/Script**:
  - Primary Display/Impact: `Mona Sans Variable` (`font-variation-settings: "wght" 660, "wdth" 93`, uppercase, `line-height: 0.906`, `letter-spacing: -0.0625rem`).
  - Keyword Accent (`<strong>`): Contrasting expressive serif/script (`Brier` / `Instrument Serif`, `font-size: 1.12em`, `line-height: 0.83`, `letter-spacing: -0.03em`) inside hero and impact statements.
  - Telemetry Mono: `JetBrains Mono` (`0.72rem`, `0.08em–0.14em` tracking, uppercase) for eyebrows, coordinates, and status badges.

## 3. Structural Rhythm & Layout Geometry

1. **Theme-Flipping Sticky Header (`[data-nav-theme="light"|"dark"]`)**: Transparent top bar with rotating emblem, frosted pill mid-nav (`rgba(17,17,18,0.42)` + `backdrop-filter: blur(12px)`), and split-text pill CTA that flips ink color automatically across olive, bone, and lime bands.
2. **Topographic 3D Hero + Floating Telemetry Card**: Full-viewport `#282c20` stage with interactive 3D elevation isolines + wireframe craft, anchored by bottom-left condensed/serif H1 and bottom-right 3-metric telemetry card.
3. **Warm Bone Dual-Envelope Split Band**: `#f4f4ed` section featuring two side-by-side panels whose radial masks morph on hover (`clip-path: ellipse(100% 50% at 50% 50%)` -> `ellipse(78% 50% at 50% 50%)`).
4. **Chamfered Hardware Vault + Electric Lime Marquee Footer**: 4-column `45deg` notched-corner cards (`polygon(1.25rem 0, ...)`) with `ellipse(130% 130% at 50% 0%)` hover reveals, followed by a full-bleed `#d2ff00` marquee footer.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Dual-Line Split-Text Kinetic Button**: Wrap button labels in an `overflow: hidden` `1.15em` mask with `text-shadow: 0 1.15em 0 currentColor`; on hover, translate `Y(-1.15em)` over `0.5s cubic-bezier(0.65, 0.05, 0, 1)`.
- **Scroll-Driven Nav Polarity Flip**: Track section bounds via scroll/`IntersectionObserver` and toggle `[data-nav-theme]` between `light` (`#f4f4ed`) and `dark` (`#282c20`) smoothly over `0.75s`.
- **Damped 3D Topographic & Artifact Canvases**: Lerp pointer coordinates (`0.05` damping) for smooth 3D wireframe pitch/yaw without jitter; honor `prefers-reduced-motion: reduce`.

## 5. Visual Asset & Craft Guardrails

- **No Generic Neon-on-Black Cyberpunk**: Keep the dark ground strictly warm olive-slate (`#282c20`), never pure `#000` or `#0a0a0f`, and pair `#d2ff00` lime with warm bone (`#f4f4ed`) for editorial breathing room.
- **Controlled Script Contrast**: Reserve the italic serif/script `<strong>` treatment strictly for 1–2 punch words per display headline—never use it in telemetry tables or body copy.
