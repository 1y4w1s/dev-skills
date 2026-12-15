# Template: `luminous-shader-grid`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Luminous Kinetic Geometry & Real-Time Shader Infrastructure (`High-Key White/Indigo Architectural Grid + WebGL Silk Wave + 3D Fibonacci Globe`).
- **Best Fit**: Global infrastructure platforms, developer/API flagships, cloud/energy/logistics telemetry networks, and fintech/protocol systems that require immediate visual awe on a crisp high-key architectural canvas contrasted with a deep midnight-indigo 3D globe band.
- **Anti-Fit**: Editorial long-form magazines, dark-only gaming/cyberpunk sites, or sparse static brochure pages without live interactive telemetry widgets.
- **Motion Tier**: `canvas-ambient` (real-time WebGL Simplex-Noise chromatic silk shader, rotating micro-segment spring dividers, draggable 3D Fibonacci-sphere globe with 3D→2D projected floating badges).

## 2. Design Tokens (Verified Property-Level)

### Color System & Polarity Contrast

| Token | Value | Role |
|---|---|---|
| `--bg-page` | `#ffffff` | High-key primary architectural canvas |
| `--bg-subdued` | `#f7f9fc` | Modular bento & footer surface |
| `--bg-midnight` | `#0a1026` / `#161741` | Deep midnight-indigo contrast band for 3D Globe stage |
| `--ink-solid` | `#0a2540` | Primary deep-navy headings & active controls |
| `--ink-soft` | `#425466` | Body copy & card descriptions |
| `--ink-quiet` | `#697386` | Technical labels, code tags, subtle captions |
| `--brand-ladder` | `#533afd` (`600`) · `#4032c8` (`700`) · `#665efd` (`500`) · `#9a9afe` (`300`) · `#f5f5ff` (`25`) | Primary violet-indigo CTA and interactive highlight ramp |
| `--spectrum-stops` | `#533afd` · `#ee30fb` · `#00d4ff` · `#ffd601` | 4-stop luminous chromatic ribbon for WebGL silk shader & continuous 4-column KPI text |
| `--border-dashed` | `1px dashed rgba(10, 37, 64, 0.13)` | Continuous architectural 12-column guide rails (`rgba(255,255,255,0.14)` on midnight band) |

### Chromatic Elevation & Typography

- **Multi-Layer Chromatic Shadows**: Floating product micro-widgets use `0 16px 32px rgba(50, 50, 93, 0.12), 0 4px 10px rgba(10, 37, 64, 0.06)`; projected 3D globe badges use `0 13.5px 27px -12.4px rgba(50, 50, 93, 0.22), 0 8.1px 16.2px -8.1px rgba(10, 37, 64, 0.18)`.
- **Light-Weight Modernist Display**: Hero H1 uses **`font-weight: 300`** (`letter-spacing: -0.025em`, `line-height: 1.08–1.12`, `clamp(42px, 5.2vw, 68px)`) with geometric humanist sans (`"sohne-var"`, `"Inter"`, `"SF Pro Display"`), paired with `"Source Code Pro"` monospace (`11px–13px`) for telemetry feeds, API snippets, and orbital coordinates.
- **Accordion Physics**: `--accordion-duration: 0.36s`, `--accordion-ease: cubic-bezier(0.65, 0.05, 0.36, 1)` driving CSS `grid-template-rows: 0fr -> 1fr` and `45deg` icon rotation.

## 3. Structural Rhythm & Layout Geometry

1. **Continuous `1264px` Dashed Rail Grid**: Outer container `max-width: 1264px` framed by vertical `1px dashed` border rails and 4 internal subtle dashed column guides running continuously from header to footer (switching to white-alpha dashed rails inside the midnight globe band).
2. **Hero + Full-Bleed WebGL Silk Shader (`SingleWave`)**: 7:5 asymmetric desktop split (`grid-template-columns: minmax(0, 7fr) minmax(0, 5fr)`) overlaying a live WebGL chromatic silk wave (`left: 16%..250px; width: 96%..110%`) that dissolves cleanly into `#ffffff` on the left so light-weight typography retains maximum legibility, paired with a live floating telemetry widget on the right.
3. **Interactive Rotating-Segment Section Dividers (`WhimsyDivider`)**: Replaces static `1px` rules on desktop (`>= 940px`) with an `84px–120px` hit-zone Canvas overlapping `margin-block: -42px..-60px` that rests as a crisp `1px` horizontal line and ripples smoothly on cursor glide.
4. **Continuous 4-Column Chromatic KPI Band**: 4 equal columns whose giant stat numbers (`34px–52px`) share **one single continuous `270deg` gold → magenta → indigo linear-gradient** via mathematically offset color stops per column (`col 1: -380%/-60%/95%`, `col 2: -240%/45%/170%`, `col 3: -60%/155%/270%`, `col 4: 10%/265%/380%`).
5. **Chromatic Edge-Accent Modular Bento**: 3-column crisp white cards (`border-radius: 12px`, `1px` hairline border) crowned with `4px` multi-stop gradient top bars (`#9ca5ff -> #3c0fac`, `#ffafec -> #d563fb -> #665efd`, `#ffd601 -> #ff9940 -> #f56585`) and dark syntax-highlighted API/telemetry code blocks.
6. **Deep Midnight-Indigo 3D Fibonacci Globe Band**: Full-bleed radial midnight-indigo band (`5fr / 7fr` split) hosting an interactive draggable 3D lattice globe with great-circle pulse arcs and live 3D→2D projected floating telemetry pills.
7. **Dashed-Border Field Deployment Accordion**: Full-width dashed rows (`200px 1fr 40px`) expanding smoothly (`0.36s`) into a `1fr 1fr 2fr` metric + quote grid.

## 4. Signature Interactive Mechanics (Required JS/WebGL)

- **WebGL Simplex-Noise `SingleWave` Shader**: Fragment shader computes 3-octave 3D Simplex noise (`snoise`) distorted by diagonal UV flow and damped mouse parallax (`lerp 0.04`), blended across 4 smoothly interpolated RGB spectrum stops (`lerp 0.045` on preset switch), with specular silk core highlight, subtle filmic grain (`0.028`), and `smoothstep` left/vertical alpha dissolve into `#ffffff`.
- **Rotating Micro-Segment `WhimsyDivider` (NOT a bouncing guitar string)**: Row of overlapping `12px` line segments (`length = step * 1.35`) centered on `y = height / 2`. When settled (`angle === 0`), draws a crisp `1px` horizontal line and cancels `rAF`. On horizontal `pointermove`, segments within `influenceRadius: 150px` rotate around their midpoints toward `targetAngle = ((1 + cos(dist / 150 * PI)) / 2) * 1.3 * sign(dx) * edgeFade` using spring integration (`stiffness: 0.02 + 0.1 * min(|vx|/60, 1)`, `damping: 0.92`, velocity impulse `vx * weight * 0.0015`, `edgeFadeDistance: 120px`), drawn at `lineWidth: 1.25` for a silky compass-needle / domino wave.
- **Draggable 3D Fibonacci-Sphere Globe**: Generates 2,200+ points via golden spiral (`phi = acos(-1 + 2i/N)`, `theta = sqrt(N * PI) * phi`) with tangent-plane hash jitter and 25% twinkling corona dots (`coronaCanParticipate`). Supports `cursor: grab / grabbing` inertial drag rotation (`velY = velY * 0.96 + 0.0024 * 0.04`), animated 3D lifted great-circle arcs with travelling gold packets, and DOM badges positioned via CSS variables `--ui-x`, `--ui-y`, `--ui-scale`, `--ui-opacity` (`translate3d`).

## 5. Visual Asset & Craft Guardrails

- **Visual Protagonist Budget (Max 2 Per Page)**: Never stack all four heavy mechanics (Hero Silk Shader, `WhimsyDivider`, 4-Col Gradient KPIs, and 3D Fibonacci Globe) onto a single page unless building a full flagship overview; pick at most 2 protagonists that serve the page's narrative.
- **No Static Gradient Fallbacks When WebGL Is Available**: The hero silk ribbon must be live shader-driven with smooth preset interpolation and zero harsh clipping edges against the `#ffffff` canvas.
- **Zero Divider Flicker**: Never switch divider color/stroke abruptly on an amplitude threshold; separate stationary (`angle === 0`, `1px` neutral hairline) and rotating (`angle !== 0`, `1.25px` brand accent) passes cleanly and auto-stop `rAF` once every segment settles (`|angle| < 0.001 && |vel| < 0.001`).
- **Reduced Motion**: Honor `@media (prefers-reduced-motion: reduce)` by halting shader/globe motion and falling back to crisp static `1px` section dividers.
