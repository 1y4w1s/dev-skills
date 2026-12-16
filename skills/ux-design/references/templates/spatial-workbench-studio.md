# Template Card: `spatial-workbench-studio`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: Dual-polarity (`#000000` dark / `#ffffff` light) studio with muted semantic tool accents (`--steel`, `--sand`, `--sage`, `--mauve`)
- **Motion Tier**: `canvas-ambient` (live draggable 3D WebGL2 stage with smooth preset morphing and `0.45s` `clip-path: inset(...)` device viewport transitions)
- **Best Fit**: 3D creation tools, simulation & CAD workbenches, computational science platforms, AI-native design studios, and cross-platform SDK flagships
- **Do Not Use For**: Long-form editorial magazines, warm archival paper monographs, or high-density enterprise CRUD dashboards
- **Verified**: `2026-12-15` · Live dual-polarity token & `clip-path` device morph extraction + round-trip blind test (`kinetix_lab.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --ink: #000000;
  --panel: #101010;
  --surface: #151515;
  --line: #1e1e1e;
  --line-2: #2e2e2e;
  --fg: #eeeeee;
  --mute: #8a8a8a;
  --steel: #8eb2f2;
  --sand: #f2c879;
  --sage: #6fb47e;
  --mauve: #e39fd8;
  --tint-rgb: 255, 255, 255;
  --ease-morph: cubic-bezier(0.22, 1, 0.36, 1);
}
:root[data-theme="light"] {
  --ink: #ffffff;
  --panel: #f5f5f6;
  --surface: #ffffff;
  --line: #ebebed;
  --line-2: #dadadd;
  --fg: #0e0e10;
  --mute: #6b6b72;
  --steel: #3f6dcc;
  --sand: #8c6116;
  --sage: #3a7d4b;
  --mauve: #8b3a7e;
  --tint-rgb: 0, 0, 0;
}
```

- **Typography**: Balanced geometric display sans (`500`, `clamp(36px, 5.4vw, 64px)`, `line-height: 1.04`, `letter-spacing: -0.03em`, `text-wrap: balance`) paired with `Geist Mono` / `JetBrains Mono` (`11px–13px`) for prompt bars, coordinates, and runtime tags.
- **Hairline-First Depth**: Rely on `1px solid var(--line-2)` and `backdrop-filter: blur(16px)` rather than heavy drop shadows.

## 2. Layout & Component Grammar

1. **Frosted Sticky Topbar**: `backdrop-filter: blur(16px)` bar with brand mark, centered 3-link nav (collapsing cleanly at `<=640px` without overflow), and right-aligned pill theme toggle + wired high-contrast `999px` pill CTA `<button>` (opens a real export/studio drawer or focuses the live prompt composer—never a dead button).
2. **Centered Hero + Interactive 3D Stage & Floating Prompt Bar**: Balanced `<h1>` above a `20px`-radius full-width stage (`clamp(400px, 50vw, 540px)`) backed by a `20px × 20px` editor grid (`rgba(var(--tint-rgb), 0.035)`), hosting a live draggable WebGL2/3D canvas object and a bottom-anchored frosted prompt composer (`1px solid var(--line-2)`, hairline-first—no heavy dark drop shadow) with preset chips and interactive text prompt submission.
3. **Morphing Device-Viewport Stage (`--dv-*`)**: 3-way pill `<button>` switcher (`Desktop` / `Tablet` / `Mobile`, `>=44px` mobile height) controlling a single `clamp(420px, 46vw, 560px)` stage whose bezel variables and inner `clip-path: inset(...) round var(--dv-srad)` morph smoothly (`0.45s var(--ease-morph)`) **around an actually mounted live canvas** synced to the active preset—never a static text box labeled `LIVE / 60 FPS`.
4. **3-Column Runtime Matrix with Live Gizmo Previews**: 3 equal `16px`-radius cards (collapsing to `1fr` at `<=768px`) tagged with `--steel`, `--sand`, and `--sage` pills, each housing a `16px` radial-dot gizmo preview box with a `--sand` bounding box, 4 `6px` corner handles, and real runtime vector/mesh readout (never empty placeholder boxes).

## 3. Motion & Interaction

- **Single-Canvas `clip-path` Device Morphing**: Keep the live WebGL2/3D canvas mounted continuously inside `.dv-stage` when switching viewports—animate only CSS custom properties (`--dv-l/t/r/b`, `--dv-srad`) on `.dv-stage[data-device="..."]` while reporting real computed frame telemetry.
- **Live Parameter-Morphed 3D Assembly**: Clicking preset chips or submitting the prompt composer smoothly interpolates 3D vertex/point positions (`current[i] += (target[i] - current[i]) * 0.08`) with pointer-drag and touch-drag orbit (`rotX`, `rotY`).
- **Reduced Motion**: Implement both CSS `@media (prefers-reduced-motion: reduce)` and JS checks to stop idle auto-rotation and shorten `clip-path` transitions while keeping preset switching, theme toggle, and drag orbit responsive.

## 4. Anti-Patterns (Hard Bans)

- Never use neon saturation on `--steel`, `--sand`, `--sage`, or `--mauve`; keep all four semantic accents muted and calibrated separately for dark and light grounds.
- Never replace the live interactive 3D hero or morphing device stage with static screenshots or empty panels labeled `LIVE / 60 FPS`.
- Never leave the topbar primary CTA unwired or add heavy `rgba(0,0,0,0.28)` drop shadows to the frosted composer.

## 5. Blind-Test Prompt Skeleton

````
Build a single-page workbench flagship for [BRAND] in the [DOMAIN] domain using the `spatial-workbench-studio` aesthetic:
- Dual-Polarity Palette & Type: Dark (#000000 / #101010 / #151515) and light (#ffffff / #f5f5f6) theme switcher with muted semantic accents (--steel #8eb2f2, --sand #f2c879, --sage #6fb47e, --mauve #e39fd8) and 1px hairline borders (zero heavy drop shadows); pair geometric sans (500, text-wrap: balance) single <h1> display headline with JetBrains Mono (>=12px) prompt/coordinate chrome.
- Topbar & Hero Stage: Include a frosted sticky topbar with 3-link nav, theme toggle, and a wired primary CTA <button> (opens a live spec/export sheet matching active state), plus a 20px-radius hero stage backed by a 20px editor grid hosting a draggable 3D canvas object whose geometry morphs smoothly across clickable preset chips and prompt input in a floating frosted composer.
- Viewport Stage & Matrix: Add a 3-way Desktop/Tablet/Mobile device-viewport stage that morphs a genuinely mounted live canvas via CSS clip-path: inset(...) over 0.45s cubic-bezier(0.22, 1, 0.36, 1) and a 3-column runtime matrix with --sand selection gizmo bounding boxes containing live schematic previews.
- Mobile & Guardrails: Ensure clean 390px stacking, CSS + JS prefers-reduced-motion: reduce fallbacks, and forbid neon saturation.
````
