# Volumetric Particle Chamber

## 1. Header Metadata

- **Template ID**: `volumetric-particle-chamber`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Dark spatial void (`#000000` stage / `#161616` specular floor) with bioluminescent photonic accents
- **Motion Tier**: `canvas-ambient`
- **Best Fit**: Spatial audio/photonic labs, interactive 3D installations, creative technology flagships, generative AI/simulation portals, immersive exhibition previews
- **Do Not Use For**: Long-form documentation, dense SaaS dashboards, multi-column e-commerce catalogs, print-first editorial monographs
- **Verified**: 2026-12-15 · Blind test on `Lumina Resonance` (acoustic-photonic metamaterial lab)

## 2. Visual Invariants & Tokens

```css
:root {
  --bg-void: #000000;
  --bg-floor: #161616;
  --ink-primary: #ffffff;
  --ink-muted: rgba(255, 255, 255, 0.56);
  --ink-dim: rgba(255, 255, 255, 0.32);

  /* Bioluminescent Spatial Palette */
  --fresnel-ice: #b4e0e3;
  --floor-cyan: #93e5ff;
  --fog-teal: #1a90ad;
  --core-violet: #c64dff;
  --core-indigo: #422ea3;
  --core-mint: #84c8c3;
  --rim-magenta: #d600ff;
  --area-emerald: #0bed90;
  --streak-halo: #cceeff;

  /* Translucent HUD Surfaces */
  --hud-surface: rgba(10, 12, 16, 0.58);
  --hud-border: rgba(180, 224, 227, 0.18);

  /* Typography */
  --font-display: 'Space Grotesk', system-ui, -apple-system, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, monospace;
  --ease-expo: cubic-bezier(0.16, 1, 0.3, 1);
}
```

- **Stage Lock**: `html, body, #stage { width: 100%; height: 100%; overflow: hidden; touch-action: none; background: #000000; }` — never use standard document scrollbars.
- **Typography Scale**: Display title `clamp(32px, 4.6vw, 64px)` at weight `300` with a single `700` bold keyword contrast; body description `clamp(13px, 1.15vw, 15px)` at weight `300`; HUD telemetry and waypoint pills in `11px` uppercase monospace (`letter-spacing: 0.08em–0.16em`).
- **Camera & Optical Parameters**: Narrow telephoto perspective (`fov: 30deg`), subtle gaze parallax (`lerp: 0.06–0.08`), additive HDR particle blending (`gl.SRC_ALPHA, gl.ONE`), and soft radial vignette + anamorphic horizontal streak (`#cceeff`).

## 3. Layout & Component Grammar

- **Full-Viewport Spatial Canvas**: A fixed `#gl-canvas` (`z-index: 1`) owns 100% of the viewport behind a subtle edge vignette (`z-index: 2`), serving as the sole visual protagonist.
- **Corner-Anchored Minimal HUD (`z-index: 10`) & 390px Stacking**: Four corners carry lightweight floating chrome with `pointer-events: none` on the wrapper and `pointer-events: auto` only on interactive `<button>` controls:
  - **Top-Left**: Brand lockup with a `7px` glowing status dot + 1-line live camera/waypoint telemetry (`CHAMBER 01/04 · FOV 30° · VIEW +0.00, +0.00`) populated from live JS constants with near-zero signed floats clamped (`|n| < 0.005 ? 0 : n`) so `-0.00` never appears.
  - **Top-Right**: Frosted pill capsule (`backdrop-filter: blur(16px)`) housing 3–4 spatial waypoint `<button>` controls (`999px` radius, `>=44px` mobile touch target, explicit `aria-label` when visible text is numeric `01`–`04`, consistent domain noun across HUD/modal/JSON).
  - **Bottom-Left**: Kicker with `24px` hairline rule, single `<h1>` 2-word light/bold display headline, and 1–2 sentence chamber thesis (`max-width: 46ch`).
  - **Bottom-Right**: Single frosted `999px` CTA `<button>` (`Inspect Chamber ↗`) + optional single-parameter live control whose readout uses `white-space: nowrap` and enough width to stay single-line across `1440px`/`820px`/`390px`.
  - **Mobile (`<=640px`, `390×844`)**: Switch from 4-corner absolute positioning to a flex column (`justify-content: space-between`) with a stacked top bar (brand + compact waypoint pills) and a stacked bottom block (headline + full-width CTA button) so zero HUD text or pills ever overlap.
- **Slide-Over Dossier Drawer**:
  - Clicking the CTA opens a single translucent obsidian modal (`rgba(14, 16, 22, 0.86)`, `16px` radius, `1px solid rgba(180, 224, 227, 0.24)`, `Escape` + close `<button>`) that stays `inert` + `visibility: hidden` when closed.
  - Keep domain parameters in the `2x2` grid and place renderer specs (`WebGL2 gl.POINTS`, `FOV`) and literature/data references in a separate footnote; keep copied JSON snapshots and status messages synced to the exact exported schema (`illustrativeParameters`, `liveView`, `renderer`, `timestamp`, `source`).

## 4. Motion & Interaction

- **WebGL2 Curl-Noise Particle Core**:
  - Render `3,000–5,000` real WebGL2 `gl.POINTS` GPU particles driven by 3D trigonometric/curl turbulence inside a refractive containment cube wireframe, morphing smoothly (`lerp: 0.055`) between 4 spatial geometries (Singularity Sphere, 3D Metamaterial Lattice, Standing Wave Plane, Helical Z-Vortex).
  - Declare explicit `precision highp float;` in both vertex and fragment shaders and assert `gl.getProgramParameter(prog, gl.LINK_STATUS)` after `linkProgram` so shared uniforms never fail to link silently and degrade soft circular points into static squares; if WebGL2 is unavailable, fall back to Canvas 2D and report the exact fallback count.
- **Screen-Space Mouse Fluid Impulse**: Pointer position projects into NDC clip space to displace nearby particles and boost their brightness toward `#cceeff` ice-white, while the view camera tracks cursor offset with smooth exponential damping.
- **Discrete Waypoint Navigation**: Wheel delta (debounced `520ms`), vertical touch swipe (`touchstart`/`touchend`), `1–4` number keys, `ArrowLeft`/`ArrowRight`/`ArrowUp`/`ArrowDown` keys, or pill clicks smoothly fly the camera (`camPos` + `lookAt`) and crossfade the chamber palette (`#C64DFF`/`#84C8C3` -> `#0bed90`/`#d600ff` -> `#93e5ff`/`#1a90ad` -> `#cceeff`/`#C64DFF`).
- **`prefers-reduced-motion` Fallback**: CSS `@media (prefers-reduced-motion: reduce)` (`transition: none !important; animation: none !important;`) and JS checks halt continuous curl turbulence and camera wobble while preserving waypoint switching, pointer view response, and synchronous reflow focus into the dossier modal.

## 5. Anti-Patterns (Hard Bans)

- **Never enable vertical page scrolling or stack traditional marketing bands** (`#stage` must remain `100vh`/`overflow: hidden`).
- **Never mismatch vertex/fragment shader uniform precision or skip `LINK_STATUS` verification** — silent program link failure breaks particle visuals with zero thrown page errors.
- **Never leave closed dossier modals without `inert` + `visibility: hidden`**, or use numeric-only (`01`–`04`) waypoint buttons without descriptive `aria-label` attributes.
- **Never mix renderer specs (`WebGL2`, `FOV`) into domain parameter cells** or hardcode counts that contradict runtime code; isolate renderer/source notes in a labeled footnote.
- **Never let corner HUD blocks collide on `390px` viewports** — use stacked top/bottom flex safe bands below `640px`.
- **Never clutter the center viewport with cards, carousels, or opaque panels** — the 3D containment cube and particle core own the center 70% of the screen.
- **Never use opaque gray drop shadows or harsh `0px` brutalist borders on HUD pills** — use `backdrop-filter: blur()` with `1px` translucent Fresnel ice hairlines (`rgba(180, 224, 227, 0.18–0.34)`).
- **Never tack on unrelated 2D widgets (charts, oscilloscopes, multi-card grids)** over the spatial scene.

## 6. Blind-Test Prompt Skeleton

````
Build a full-viewport locked (`100vw x 100vh`, `overflow: hidden`, `touch-action: none`) WebGL2 spatial chamber landing experience for [BRAND], a [DOMAIN] organization:
- Palette & Polarity: Use `#000000` void and `#161616` obsidian floor polarity with `#b4e0e3` Fresnel ice, `#1a90ad` atmospheric teal fog, and `[PRIMARY_ACCENT]` / `#c64dff` / `#0bed90` / `#93e5ff` bioluminescent particle accents.
- WebGL2 Scene & Waypoints: Render a real-time 3D WebGL2 scene (`fov: 30deg` perspective camera with smooth mouse gaze parallax) featuring a refractive containment cube wireframe, an obsidian perspective floor grid, an anamorphic horizontal lens-streak backdrop, and 4,500+ additive HDR curl-noise `gl.POINTS` particles reacting to cursor velocity in screen space.
- Navigation & Palette Crossfade: Morph smoothly across 4 discrete spatial waypoints (Singularity Core, 3D Lattice, Standing Wave Plane, Helical Z-Vortex) with per-waypoint palette crossfade triggered by scroll wheel (520ms debounce), touch swipe, keys 1-4/Arrow keys, or top-right frosted pill `<button>` controls (active `#b4e0e3` fill + `#000` ink).
- HUD, Dossier & Reduced Motion: Anchor a minimal corner HUD using `Space Grotesk` (single `<h1>` at `300` light with one `700` bold keyword) and `JetBrains Mono` (live FOV/gaze telemetry) stacking cleanly on `390px` mobile, plus a bottom-right pill CTA `<button>` opening a translucent obsidian dossier modal (`2x2` spec grid synced to runtime constants, Escape to close) and CSS + JS `prefers-reduced-motion: reduce` fallbacks.
````
