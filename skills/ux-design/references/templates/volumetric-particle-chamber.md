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
- **Corner-Anchored Minimal HUD (`z-index: 10`)**: Four corners carry lightweight floating chrome with `pointer-events: none` on the wrapper and `pointer-events: auto` only on interactive controls:
  - **Top-Left**: Brand lockup with a `7px` glowing status dot + 1-line live camera/waypoint telemetry (`CHAMBER 01/04 · FOV 30° · GAZE +0.00, +0.00`).
  - **Top-Right**: Frosted pill capsule (`backdrop-filter: blur(16px)`) housing 3–4 spatial waypoint buttons (`999px` radius; active state flips to solid `#b4e0e3` with `#000000` ink).
  - **Bottom-Left**: Kicker with `24px` hairline rule, 2-word light/bold display headline, and 1–2 sentence chamber thesis (`max-width: 46ch`).
  - **Bottom-Right**: Single frosted `999px` CTA pill (`Inspect Chamber ↗`) + subtle keyboard/wheel navigation hint.
- **Slide-Over Dossier Drawer**: Clicking the CTA opens a single translucent obsidian modal (`rgba(14, 16, 22, 0.86)`, `16px` radius, `1px solid rgba(180, 224, 227, 0.24)`) with a `2x2` specification grid, keeping deep telemetry off the main canvas.

## 4. Motion & Interaction

- **WebGL2 Curl-Noise Particle Core**: 3,000–5,000 GPU particles driven by 3D trigonometric/curl turbulence, morphing smoothly (`lerp: 0.055`) between 4 distinct spatial geometries (Singularity Sphere, 3D Metamaterial Lattice, Standing Wave Plane, Helical Z-Vortex) across waypoints.
- **Screen-Space Mouse Fluid Impulse**: Pointer position projects into NDC clip space to displace nearby particles and boost their brightness toward `#cceeff` ice-white, while `GazeCamera` tracks cursor offset with smooth exponential damping.
- **Discrete Waypoint Navigation**: Wheel delta (debounced `520ms`), `1–4` number keys, arrow keys, or pill clicks smoothly fly the camera (`camPos` + `lookAt`) and crossfade the chamber palette (`#C64DFF`/`#84C8C3` -> `#0bed90`/`#d600ff` -> `#93e5ff`/`#1a90ad` -> `#cceeff`/`#C64DFF`).
- **`prefers-reduced-motion` Fallback**: Halts continuous curl turbulence and camera wobble while preserving crisp waypoint switching, gaze pointer response, and dossier inspection.

## 5. Anti-Patterns (Hard Bans)

- **Never enable vertical page scrolling or stack traditional marketing bands** (`#stage` must remain `100vh`/`overflow: hidden`).
- **Never clutter the center viewport with cards, carousels, or opaque panels** — the 3D containment cube and particle core own the center 70% of the screen.
- **Never use opaque gray drop shadows or harsh `0px` brutalist borders on HUD pills** — use `backdrop-filter: blur()` with `1px` translucent Fresnel ice hairlines (`rgba(180, 224, 227, 0.18–0.34)`).
- **Never tack on unrelated 2D widgets (charts, oscilloscopes, multi-card grids)** over the spatial scene.

## 6. Blind-Test Prompt Skeleton

````
Build a full-viewport locked (`100vw x 100vh`, `overflow: hidden`) WebGL2 spatial chamber landing experience for [BRAND], a [DOMAIN] organization, using `#000000` void and `#161616` obsidian floor polarity with `#b4e0e3` Fresnel ice, `#1a90ad` atmospheric teal fog, and `[PRIMARY_ACCENT]` / `#c64dff` / `#0bed90` / `#93e5ff` bioluminescent particle accents. Render a real-time 3D WebGL2 scene (`fov: 30deg` perspective camera with smooth mouse gaze parallax) featuring a refractive containment cube wireframe, an obsidian perspective floor grid, an anamorphic horizontal lens-streak backdrop, and 4,500+ additive HDR curl-noise particles that react to cursor velocity in screen space and morph smoothly across 4 discrete spatial waypoints (Singularity Core, 3D Lattice, Standing Wave Plane, Helical Z-Vortex) triggered by scroll wheel, keys 1-4, or top-right frosted pill buttons. Anchor a minimal corner HUD using `Space Grotesk` (`300` light display title with one `700` bold keyword) and `JetBrains Mono` (`11px` uppercase telemetry) with zero center-screen obstructions, plus a single bottom-right pill CTA that opens a translucent obsidian dossier drawer (`2x2` spec grid) and a `prefers-reduced-motion` fallback that pauses continuous turbulence while preserving waypoint transitions.
````
