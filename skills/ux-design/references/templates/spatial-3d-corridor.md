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
   - Place top-left brand lockup with glowing `6px` frost dot, top-right native `<button>` `SOUND: OFF/ON` toggle (real Web Audio API synth disclosed as synthesized audio, or explicit mute state), right-edge Vertical Depth Rail (`00` → `03`) with `>=44px` hit targets, and a bottom live coordinate bar.
   - At `<=640px` (`390×844`), dock the depth rail and bottom coordinate bar inside one shared flex-column container (`gap >= 8px`, `position: static` children) rather than independent fixed bottom offsets, guaranteeing `0 px²` rail/bottom overlap and intact `>=44px` tap targets.
3. **3D-to-2D Projected Spatial Callout Pins**:
   - Render native `<button>` DOM cards (`1px` hairline + `6px` corner brackets) positioned via `translate3d` from world-space coordinates (`vpMat * vec4(pos, 1.0)`), linked to monoliths by SVG `stroke-dasharray: 3 3` leader lines.
   - Clamp each pin's screen coordinates using its **measured rendered width/height** (`offsetWidth`/`offsetHeight`) and active hero/rail safe-zone rectangles so cards never clip off-viewport or overlap hero copy; pair the pin with a persistent active-station inspect `<button>` so every stage remains inspectable.
4. **Slide-In Detail Inspection Panel**:
   - Clicking a pin or active-station inspect button orbits the camera, narrows FOV (`32° -> 26°`), and opens a left-anchored `min(400px, calc(100vw - 24px))` frosted drawer (`ESC // RETURN TO CORRIDOR`) with verifiable external reference links.
   - Keep closed drawers `inert` + `visibility: hidden`; on close, restore pin visibility (`renderOnce()`) **before** focusing the triggering pin, falling back to the persistent inspect `<button>` if the pin is hidden so focus never drops to `document.body`.

## 3. Motion & Interaction

- **Virtual Scroll Z-Corridor + Exponential Damping + Touch Parity**:
  - Capture `wheel`, `touchstart`/`touchmove` vertical drag, and `ArrowUp`/`ArrowDown` into `targetScroll ∈ [0, 1]`; integrate `smoothScroll += (targetScroll - smoothScroll) * (1 - exp(-5.5 * dt))` (clamped `dt <= 0.05`) to drive camera `Z` (`+14 -> -60`) and `FOV` (`32° -> 40°`).
  - Derive HUD `DEPTH` via piecewise-linear interpolation across station scroll stops so HUD depth, rail state, and drawer readings match identically at every station; compute `CAM Z`, `FOV`, and particle counts from live runtime constants.
- **Procedural 3D Terrain + Fresnel Crystal Monoliths**:
  - Render a dual-pass WebGL2 displaced height-field with exponential fog (`exp(-dist * 0.032)`) + faceted octahedral prisms (`depthMask(false)` glass pass + `gl.LINES` edge pass) and `1,400+` depth-attenuated particles; if WebGL2 fails, render a density-matched procedural 3D Canvas fallback.
  - Declare explicit `precision highp float;` in every vertex and fragment shader and assert `gl.getProgramParameter(prog, gl.LINK_STATUS)` after `linkProgram`.
- **Reduced Motion**: Honor `@media (prefers-reduced-motion: reduce)` in CSS (`transition: none !important; animation: none !important;`) and JS (instant camera jumps + synchronous reflow before `.focus()` when opening the drawer).

## 4. Anti-Patterns (Hard Bans)

- Never use raw linear frame steps for camera damping—always use `1 - Math.exp(-speed * dt)` with `dt <= 0.05`.
- Never render inverted or clipping 2D pins: hide pins whenever `w <= 0.1`, `dist > 38`, `dist < 2.2`, or during Detail Inspection mode, and never clamp pins with a hardcoded width smaller than the rendered card.
- Never omit `touchmove` virtual scrolling on mobile, or position the depth rail and bottom bar with independent fixed offsets at `<=640px` where they can overlap.
- Never leave a closed drawer focusable (`inert` omitted) or restore focus to a hidden pin before `renderOnce()` runs (dropping focus to `document.body`).
- Never ship contradictory telemetry (e.g., global linear depth drifting from station values) or leave `SOUND` / HUD buttons unwired.
- Never rely on external `.glb` binary meshes for standalone deliverables; generate terrain and monoliths procedurally in WebGL2 with matching `highp` shader precision and `LINK_STATUS` checks.

## 5. Blind-Test Prompt Skeleton

````
Build an interactive 3D spatial corridor experience for [BRAND] in the [DOMAIN] domain using the `spatial-3d-corridor` aesthetic:
- Palette & Type: #09121f abyssal midnight ground with exponential fog, #d1e3ff glacial frost wireframes and corner brackets, and rgba(9, 18, 31, 0.56) frosted HUD panels; pair Space Grotesk (explicit font-weight: 500) hero display typography with IBM Plex Mono (400, 500, uppercase 0.14em tracking) telemetry chrome.
- 3D Scene & Controls: Lock the viewport (100vw x 100vh, overflow hidden, touch-action none) with a procedural WebGL2 canyon terrain, floating Fresnel octahedral crystal monoliths, and 1,400+ depth-attenuated particles driven by wheel, touchmove drag, and ArrowUp/ArrowDown Z-flythrough with exponential damping (1 - exp(-speed * dt)) and mouse-basis parallax.
- Projected Pins & Chrome: Project 3D monolith anchors onto native <button> 2D DOM callout pins connected by SVG dashed leader lines (with clean frustum/distance culling), add a right-edge depth jump rail, a wired SOUND toggle, and a click-to-orbit frosted detail inspection drawer (ESC to close).
- Mobile & Reduced Motion: Enforce collision-free 390px mobile safe zones, code-synced telemetry numbers, and CSS + JS prefers-reduced-motion: reduce fallbacks.
````
