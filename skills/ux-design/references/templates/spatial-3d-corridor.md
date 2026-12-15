# Template: `spatial-3d-corridor`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: True 3D Spatial Corridor & Projected Telemetry HUD (`Full-Viewport WebGL2 Z-Flythrough + Procedural Terrain & Fresnel Crystal Monoliths + 3D-to-2D Projected Callout Pins`).
- **Best Fit**: Deep-tech spatial platforms, orbital/oceanic/geospatial surveys, immersive product worlds, interactive 3D archives, and flagship experiential launches where scrolling literally flies the camera through 3D space rather than scrolling a flat document.
- **Anti-Fit**: Text-heavy documentation, dense SaaS CRUD tables, e-commerce catalogs with many SKUs, or low-end static landing pages where 3D depth adds friction rather than immersion.
- **Motion Tier**: `canvas-ambient` (continuous 60fps WebGL2 Z-axis camera flythrough, dynamic FOV shift, mouse-driven camera basis parallax, floating Fresnel crystal monoliths, and exponential damping).

## 2. Design Tokens (Verified Property-Level)

### Atmospheric & Glacial-Slate Color System

| Token | Value | Role |
|---|---|---|
| `--bg-deep` | `#09121f` | Abyssal midnight ground & exponential distance fog |
| `--bg-slate` | `#2d3133` / `#1c2836` | Elevated translucent HUD & terrain mid-tone |
| `--fog-slate` | `#6b7685` / `#a0a5b1` | Muted telemetry captions & atmospheric horizon |
| `--frost` | `#d1e3ff` | Crisp Fresnel rim highlights, wireframes, active rail ticks, corner brackets |
| `--ice` | `#f0f6ff` / `#ffffff` | Primary display headlines & active telemetry readouts |
| `--hud-bg` | `rgba(9, 18, 31, 0.56)` | Frosted-glass HUD container fill (`backdrop-filter: blur(12px..18px)`) |
| `--hud-border` | `rgba(209, 227, 255, 0.22)` | 1px technical hairline borders & `6px` corner bracket accents |

### Typography & Spatial Scale

- **Monospace Telemetry Primary**: `IBM Plex Mono` (`400`, `500`), `10px–13px`, `letter-spacing: 0.12em–0.20em`, uppercase for sector codes, coordinates (`Z`, `FOV`, `DEPTH`), depth rail labels, and interactive `SOUND: ON/OFF` controls.
- **Spatial Display**: `Space Grotesk` or geometric sans (`500` weight, `clamp(34px, 4.6vw, 60px)`, `line-height: 1.02`, `letter-spacing: -0.02em`) with soft depth shadow (`0 10px 40px rgba(9, 18, 31, 0.8)`) for the Stage 0 hero title, dissolving upward as Z-travel begins.

## 3. Structural Rhythm & Layout Geometry

1. **Locked Full-Viewport 3D Canvas (`overflow: hidden; touch-action: none`)**: `#webgl` spans `100vw × 100vh` (`position: fixed; inset: 0`), layered beneath an atmospheric radial/vertical vignette (`z-index: 2`), an SVG dashed-leader-line overlay (`#hud-lines`, `z-index: 3`), 3D-projected DOM callout pins (`z-index: 6`), and fixed perimeter HUD chrome (`z-index: 10`).
2. **Perimeter Telemetry Chrome (Four-Edge Anchoring)**:
   - **Top-Left**: Brand lockup with glowing `6px` frost dot + uppercase survey subtitle.
   - **Top-Right**: `SOUND: OFF/ON` Web Audio toggle (muted by default, synthesized on user gesture).
   - **Right Edge**: Vertical Depth Rail (`00 SURFACE` → `03 TRENCH`) with `14px -> 28px` glowing active tick indicators for instant Z-stage jumping.
   - **Bottom-Left / Bottom-Right**: Live telemetry bar (`DEPTH`, `CAM Z`, `FOV`, `PRESSURE`) + `SCROLL / ↑ ↓ TO FLY THROUGH SPACE` cue.
3. **3D-to-2D Projected Spatial Callout Pins**: DOM cards (`min-width: 196px`, `1px` hairline + `6px` `::before`/`::after` corner brackets) positioned each frame via `translate3d` from world-space coordinates (`vpMat * vec4(pos, 1.0)`), connected to their 3D monoliths by dynamic SVG dashed leader lines (`stroke-dasharray: 3 3`).
4. **Slide-In Detail Inspection Panel**: Clicking any spatial pin or monolith flies the 3D camera into close-up orbit, narrows FOV (`32° -> 26°`), and slides open a left-anchored `400px` frosted detail card (`ESC // RETURN TO CORRIDOR`).

## 4. Signature Interactive Mechanics (Required JS/WebGL2)

- **Virtual Scroll Z-Corridor + Exponential Damping**: Captures `wheel`, `touchstart`/`touchmove`, and `ArrowUp`/`ArrowDown` into normalized `targetScroll ∈ [0, 1]`. Every frame integrates `smoothScroll += (targetScroll - smoothScroll) * (1 - exp(-5.5 * dt))` (frame-rate independent—never raw linear steps) to drive camera `Z` (`+14 -> -60`), gentle sinusoidal `X/Y` corridor banking, and dynamic `FOV` (`32° -> 40°`).
- **Mouse-Basis Parallax**: Normalized cursor `[-1, 1]` smoothly damped (`1 - exp(-6.0 * dt)`) offsets both `camPos` and `camTarget` asymmetrically so foreground monoliths, mid-ground terrain, and background particles exhibit genuine parallax depth.
- **Procedural 3D Terrain + Wireframe Dual-Pass**: Displaced canyon height-field rendered in two passes—solid Fresnel-lit dark-slate base with exponential distance fog (`exp(-dist * 0.032)`) followed by a subtle translucent frost wireframe pass (`uWireframe: 1.0`).
- **Fresnel Crystal Monoliths + Depth-Attenuated Particles**: Faceted 3D octahedral prisms (`depthMask(false)` glass pass + crisp `gl.LINES` wireframe edge pass) hovering at distinct Z-depths, surrounded by 1,400+ depth-attenuated `gl_PointSize` particles (`clamp(24.0 / max(dist, 1.2), 1.5, 6.5)`).

## 5. Visual Asset & Craft Guardrails

- **Zero Frame-Rate Jitter**: All camera positions, FOV transitions, mouse parallax, and detail-mode camera flights MUST use `1 - Math.exp(-speed * dt)` exponential damping with clamped `dt <= 0.05`.
- **Clean Frustum & Distance Culling on Projected HUD**: Hide projected 2D pins (`opacity: 0; pointer-events: none`) whenever `w <= 0.1` (behind camera), `dist > 38` (too far in fog), `dist < 2.2` (clipping), or while Detail Inspection mode is active so pins never invert or clutter the viewport.
- **No Unrequested External `.glb` Dependencies**: When building standalone deliverables, generate terrain, crystal/geodesic geometry, and particle fields procedurally in WebGL2 so the experience loads instantaneously and never fails on missing binary meshes.
