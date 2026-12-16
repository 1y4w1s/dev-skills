# Template Card: `spatial-3d-corridor`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: Deep abyssal slate (`#09121f`) + glacial frost (`#d1e3ff`) + frosted-glass HUD (`rgba(9, 18, 31, 0.56)`)
- **Motion Tier**: `canvas-ambient` (60fps WebGL2 Z-axis camera flythrough, dynamic FOV shift, damped mouse-basis parallax, and Fresnel crystal monoliths)
- **Best Fit**: Deep-tech spatial platforms, orbital/oceanic/geospatial surveys, immersive 3D archives, and flagship experiential launches
- **Do Not Use For**: Text-heavy documentation, dense SaaS CRUD tables, or multi-SKU e-commerce catalogs
- **Verified**: `2026-12-15` · Live WebGL2 Z-corridor + 3D→2D projected pin mechanics + round-trip blind test (`abyssal_09.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --bg-deep: #09121f;
  --bg-slate: #2d3133;
  --bg-terrain: #1c2836;
  --fog-slate: #6b7685;
  --fog-muted: #a0a5b1;
  --frost: #d1e3ff;
  --ice: #f0f6ff;
  --hud-bg: rgba(9, 18, 31, 0.56);
  --hud-border: rgba(209, 227, 255, 0.22);
  --hud-blur: 14px;
  --title-shadow: 0 10px 40px rgba(9, 18, 31, 0.8);
}
```

- **Typography**: `IBM Plex Mono` (`400`, `500`, `10px–13px`, `letter-spacing: 0.12em–0.20em`, uppercase) for sector codes, live coordinates (`Z`, `FOV`, `DEPTH`), depth rail labels, and `SOUND: ON/OFF` controls; `Space Grotesk` (`font-weight: 500` explicitly set—never UA default `700`, `clamp(30px, 4.6vw, 60px)`, `line-height: 1.02`, `letter-spacing: -0.02em`) for the Stage 0 hero `<h1>`.

## 2. Layout & Component Grammar

1. **Locked Full-Viewport 3D Canvas (`overflow: hidden; touch-action: none`)**: `#webgl` spans `100vw × 100vh` (`position: fixed; inset: 0`), layered beneath an atmospheric radial vignette (`z-index: 2`), an SVG dashed-leader-line overlay (`z-index: 3`), 3D-projected DOM callout pins (`z-index: 6`), and perimeter HUD chrome (`z-index: 10`).
2. **Four-Edge Perimeter Telemetry Chrome & 390px Safe Zones**:
   - Place top-left brand lockup with glowing `6px` frost dot, top-right native `<button>` `SOUND: OFF/ON` toggle (real Web Audio API synth or explicit mute state), right-edge Vertical Depth Rail (`00` → `03`) with `>=44px` hit targets and `14px -> 28px` active tick indicators, and a bottom live coordinate bar.
   - At `<=640px` (`390×844`), reserve dedicated top (`56px`) and bottom (`76px`) safe bands, compact the depth rail to a horizontal pill bar or slim right-edge margin (`right: 12px`) with hero title constrained (`max-width: calc(100vw - 88px)`) so title, rail, and bottom HUD never collide.
3. **3D-to-2D Projected Spatial Callout Pins**: Native `<button>` DOM cards (`min-width: 196px`, `1px` hairline + `6px` corner brackets) positioned via `translate3d` from world-space coordinates (`vpMat * vec4(pos, 1.0)`), linked to monoliths by SVG `stroke-dasharray: 3 3` leader lines.
4. **Slide-In Detail Inspection Panel**: Clicking any spatial pin or monolith flies the camera into close-up orbit, narrows FOV (`32° -> 26°`), and opens a left-anchored `min(400px, calc(100vw - 24px))` frosted detail card (`ESC // RETURN TO CORRIDOR`).

## 3. Motion & Interaction

- **Virtual Scroll Z-Corridor + Exponential Damping + Touch Parity**:
  - Capture `wheel`, `touchstart`/`touchmove` vertical drag, and `ArrowUp`/`ArrowDown` into `targetScroll ∈ [0, 1]`; integrate `smoothScroll += (targetScroll - smoothScroll) * (1 - exp(-5.5 * dt))` (clamped `dt <= 0.05`) to drive camera `Z` (`+14 -> -60`) and `FOV` (`32° -> 40°`).
  - Compute every displayed metric (`DEPTH`, `CAM Z`, `FOV`, particle count) directly from live state constants—never hardcode conflicting zone/depth copy.
- **Procedural 3D Terrain + Fresnel Crystal Monoliths**: Dual-pass WebGL2 displaced height-field with exponential fog (`exp(-dist * 0.032)`) + faceted octahedral prisms (`depthMask(false)` glass pass + `gl.LINES` edge pass) and `1,400+` depth-attenuated particles. If WebGL2 context creation fails, render a density-matched procedural 3D perspective Canvas fallback and report actual rendered particle count.
- **Reduced Motion**: Honor `@media (prefers-reduced-motion: reduce)` in both CSS and JS by pausing idle drift and switching stage transitions to instant camera jumps.

## 4. Anti-Patterns (Hard Bans)

- Never use raw linear frame steps for camera damping—always use `1 - Math.exp(-speed * dt)` with `dt <= 0.05`.
- Never render inverted or clipping 2D pins: hide pins whenever `w <= 0.1`, `dist > 38`, `dist < 2.2`, or during Detail Inspection mode.
- Never omit `touchmove` virtual scrolling on mobile or let the Stage 0 title collide with the depth rail or bottom coordinate bar at `390px`.
- Never ship contradictory telemetry (e.g., claiming a depth zone or particle count that disagrees with live runtime constants) or leave `SOUND` / HUD buttons unwired.
- Never rely on external `.glb` binary meshes for standalone deliverables; generate terrain and monoliths procedurally in WebGL2.

## 5. Blind-Test Prompt Skeleton

````
Build an interactive 3D spatial corridor experience for [BRAND] in the [DOMAIN] domain using the `spatial-3d-corridor` aesthetic:
- Palette & Type: #09121f abyssal midnight ground with exponential fog, #d1e3ff glacial frost wireframes and corner brackets, and rgba(9, 18, 31, 0.56) frosted HUD panels; pair Space Grotesk (explicit font-weight: 500) hero display typography with IBM Plex Mono (400, 500, uppercase 0.14em tracking) telemetry chrome.
- 3D Scene & Controls: Lock the viewport (100vw x 100vh, overflow hidden, touch-action none) with a procedural WebGL2 canyon terrain, floating Fresnel octahedral crystal monoliths, and 1,400+ depth-attenuated particles driven by wheel, touchmove drag, and ArrowUp/ArrowDown Z-flythrough with exponential damping (1 - exp(-speed * dt)) and mouse-basis parallax.
- Projected Pins & Chrome: Project 3D monolith anchors onto native <button> 2D DOM callout pins connected by SVG dashed leader lines (with clean frustum/distance culling), add a right-edge depth jump rail, a wired SOUND toggle, and a click-to-orbit frosted detail inspection drawer (ESC to close).
- Mobile & Reduced Motion: Enforce collision-free 390px mobile safe zones, code-synced telemetry numbers, and CSS + JS prefers-reduced-motion: reduce fallbacks.
````
