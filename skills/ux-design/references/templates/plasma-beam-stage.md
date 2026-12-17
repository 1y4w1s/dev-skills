# Plasma Beam Stage

## 1. Header Metadata

- **Template ID**: `plasma-beam-stage`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Deep obsidian (`#090a0c`) with luminous lavender-white (`#dcdbff`) and plasma-beam accents (`#4da6ff`, `#bf6afb`)
- **Motion Tier**: `canvas-ambient`
- **Best Fit**: Next-gen developer workspaces, AI/photonic compilers, observability & cloud platforms, flagship product launches
- **Do Not Use For**: Print-first editorial monographs, high-key white retail catalogs, static text-only documentation
- **Verified**: 2026-12-15 · Blind test on `Aetherion` (photonic compiler & neural-bus observability)

## 2. Visual Invariants & Tokens

```css
:root {
  --bg-obsidian: #090a0c;
  --bg-surface: #111318;
  --border-slate: #2d2f31;
  --ink-primary: #ffffff;
  --ink-glow: #dcdbff;
  --ink-muted: #9ca3af;
  --plasma-violet: #bf6afb;
  --plasma-blue: #4da6ff;
  --plasma-pink: #ff4d89;
  --plasma-green: #00ca53;
  --plasma-amber: #ff990a;
  --hero-mask-x: 50%;
  --hero-mask-y: 50%;
  --hero-mask-size: 300px;
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, monospace;
}
```

- **Cursor-Tracked Radial Mask**: Hidden `48px` architectural grid revealed only inside a `300px` radial spotlight (`--hero-mask-x` / `--hero-mask-y`) following the pointer across the hero stage.
- **Luminous Display Gradient**: Hero `h1` (`clamp(44px, 6vw, 76px)`, `-0.04em` tracking) uses a vertical `#ffffff -> #dcdbff` text gradient; syntax/telemetry nodes inside the illuminated stage use the 5-color plasma spectrum (`#bf6afb`, `#ff4d89`, `#4da6ff`, `#00ca53`, `#ff990a`).

## 3. Layout & Component Grammar

- **64px Frosted Sticky Header**: `rgba(9, 10, 12, 0.78)` with `backdrop-filter: blur(14px)`, glowing `#dcdbff` orb mark, and high-contrast `#ffffff` pill CTA.
- **Volumetric Beam Hero + Top-Lit Product Stage**:
  - Left-aligned hero copy (`max-width: 600px`) occupies the dark negative space on the left while a vertical volumetric laser-plasma beam pours down on the right (`68%` X), splashing light directly onto the top edge of a `16px`-radius product workspace frame (`rgba(13, 15, 20, 0.88)` with `box-shadow: 0 -24px 90px -10px rgba(77,166,255,0.35)`).
  - **2-Pane Illuminated Stage**: `280px` left sidebar of live bus/status nodes + right tabbed code/telemetry viewer (`IR Graph` / `Waveguide` / `Latency`).

## 4. Motion & Interaction

- **Volumetric Plasma Beam Canvas**: Multi-pass additive (`globalCompositeOperation: 'lighter'`) vertical beam combining a blurred `#4da6ff -> #bf6afb -> #dcdbff` outer cone, crisp white laser core, radial impact splash pool at the product frame's top edge, and drifting plasma motes.
- **Pointer Spotlight**: `pointermove` updates `--hero-mask-x` and `--hero-mask-y` in real time to illuminate the underlying grid.
- **Interactive Stage Tabs & Beam Boost**: Clicking header CTA pulses beam intensity; switching tabs updates the illuminated code/telemetry pane immediately.
- **`prefers-reduced-motion` Fallback**: Freezes plasma mote drift and beam oscillation while keeping the volumetric beam, splash lighting, and cursor spotlight intact.

## 5. Anti-Patterns (Hard Bans)

- **Never place the volumetric beam behind centered text where it washes out typography** — anchor copy left and pour the beam onto the product stage right-of-center.
- **Never use opaque gray box shadows on the product frame** — its elevation must come from upward `#4da6ff` / `#bf6afb` impact glow (`0 -24px 90px`).
- **Never expose the entire background grid at 100% opacity** — keep it masked behind the cursor-tracked `--hero-mask-size` radial spotlight.
- **Keep reduced-motion pulses instant and narrow-screen copy legible** — under `prefers-reduced-motion: reduce`, render beam pulses as immediate static updates with zero decay `rAF` loops; on narrow viewports (`<640px`), shift the beam clear of hero copy behind a subtle dark scrim, update a visible status readout on pulse, and pair gradient `<h1>` text with a `forced-colors` `CanvasText` fallback.

## 6. Blind-Test Prompt Skeleton

````
Build a deep-obsidian (`#090a0c`) product flagship page for [BRAND], a [DOMAIN] platform:
- Palette & Beam Lighting: Feature `#dcdbff` luminous lavender-white highlights, `#4da6ff` / `#bf6afb` volumetric beam lighting, and a 5-color syntax spectrum (`#ff4d89`, `#4da6ff`, `#00ca53`, `#bf6afb`, `#ff990a`).
- Hero & Volumetric Beam: Left-align the hero copy (`Inter` `600` with `#ffffff -> #dcdbff` text gradient) while rendering an additive-blended Canvas volumetric plasma-laser beam pouring vertically at `68%` width onto the top edge of a `16px`-radius interactive product stage frame (creating an upward `#4da6ff` / `#bf6afb` impact splash glow).
- Grid, Stage & Reduced Motion: Layer a `48px` architectural grid behind a cursor-tracked `300px` CSS `mask-image` spotlight (`--hero-mask-x`, `--hero-mask-y`), include a `280px` sidebar + 3-tab code/telemetry switcher inside the stage, and provide a `prefers-reduced-motion` fallback that halts particle drift while keeping the beam and interactive tabs functional.
````
