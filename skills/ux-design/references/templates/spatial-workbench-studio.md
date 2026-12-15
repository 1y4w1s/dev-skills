# Template: `spatial-workbench-studio`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Dual-Polarity Spatial Workbench & Morphing Device Stage (`Adaptive Dark/Light Studio + Live Interactive 3D Object Stage + Clip-Path Device Morphing + 20px Spatial Canvas`).
- **Best Fit**: 3D creation tools, simulation & CAD workbenches, computational science platforms, AI-native design studios, and cross-platform SDK flagships that showcase live interactive scenes alongside multi-device deployment.
- **Anti-Fit**: Long-form editorial magazines, warm archival paper monographs, or high-density enterprise CRUD dashboards.
- **Motion Tier**: `canvas-ambient` (live draggable 3D WebGL2 stage with smooth preset morphing, `0.45s cubic-bezier(.22, 1, .36, 1)` `clip-path: inset(...)` device viewport transitions, and blinking prompt caret).

## 2. Design Tokens (Verified Property-Level)

### Dual-Polarity Studio & Muted Tool Accents

| Token | Dark Mode | Light Mode | Role |
|---|---|---|---|
| `--ink` | `#000000` | `#ffffff` | Primary page ground & inverted CTA ink |
| `--panel` | `#101010` | `#f5f5f6` | Bento card, stage, and pill container surface |
| `--surface` | `#151515` | `#ffffff` | Floating composer, HUD bar, and gizmo box fill |
| `--line` / `--line-2` | `#1e1e1e` / `#2e2e2e` | `#ebebed` / `#dadadd` | Subtle structural borders & hairline dividers |
| `--fg` / `--mute` | `#eeeeee` / `#8a8a8a` | `#0e0e10` / `#6b6b72` | Primary headings & secondary body copy |
| `--steel` | `#8eb2f2` | `#3f6dcc` | Focus rings (`1.5px solid`), active tool chips, WebGPU tag |
| `--sand` | `#f2c879` | `#8c6116` | `1px` 3D selection bounding box & corner resize handles |
| `--sage` | `#6fb47e` | `#3a7d4b` | Live status indicator & Vulkan/field tag |
| `--mauve` | `#e39fd8` | `#8b3a7e` | Section kickers & shader/material pipeline tags |

### Typography & Elevation

- **Balanced Display & Mono Pairing**: Geometric display sans (`500` weight, `clamp(36px, 5.4vw, 64px)`, `line-height: 1.04`, `letter-spacing: -0.03em`, `text-wrap: balance`) paired with `Geist Mono` (`11px–13px`) for prompt bars, coordinates, and runtime tags.
- **Hairline-First Depth**: Cards and prompt containers rely on `1px solid var(--line-2)` and `backdrop-filter: blur(16px..18px)` rather than heavy drop shadows (`0 18px 40px rgba(0,0,0,0.28)` reserved strictly for floating composer bars).

## 3. Structural Rhythm & Layout Geometry

1. **Frosted Sticky Topbar**: `backdrop-filter: blur(16px)` bar with brand mark, centered 3-link nav, and right-aligned pill theme toggle + high-contrast primary pill CTA (`border-radius: 999px`).
2. **Centered Hero + Interactive 3D Stage & Floating Prompt Bar**: Balanced headline and concise subtitle above a `20px`-radius full-width stage (`clamp(400px, 50vw, 540px)`) backed by a subtle `20px × 20px` editor grid (`rgba(var(--tint-rgb), 0.035)`), hosting a live draggable WebGL2 3D object and a bottom-anchored frosted prompt composer with clickable preset chips.
3. **Morphing Device-Viewport Stage (`--dv-*`)**: Section header with a 3-way pill switcher (`Desktop` / `Tablet` / `Mobile`) controlling a single `clamp(420px, 46vw, 560px)` stage whose hardware bezel (`--dv-l`, `--dv-t`, `--dv-r`, `--dv-b`, `--dv-rad`) and inner `clip-path: inset(...) round var(--dv-srad)` morph smoothly (`0.45s cubic-bezier(0.22, 1, 0.36, 1)`).
4. **3-Column Runtime Matrix with Selection Gizmo Previews**: 3 equal `16px`-radius cards tagged with `--steel`, `--sand`, and `--sage` pills, each housing a radial-dot (`16px 16px`) gizmo preview box with a `--sand` `#f2c879` bounding box and 4 `6px` corner handles.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Single-Canvas `clip-path` Device Morphing**: Never unmount or reload the WebGL2 canvas when switching viewports. Animate only CSS custom properties (`--dv-l/t/r/b`, `--dv-bz`, `--dv-srad`, `--dv-cam-o`) on `.dv-stage[data-device="..."]` so the live shader/3D scene continues running uninterrupted inside the resizing bezel.
- **Live Parameter-Morphed 3D Assembly**: Clicking preset chips smoothly interpolates vertex/point positions (`current[i] += (target[i] - current[i]) * 0.08`) and accent colors in real time inside the hero WebGL2 canvas, paired with pointer-drag 3D orbit (`rotX`, `rotY`).
- **Dual-Polarity CSS Variable Flip**: Toggle `data-theme="dark" | "light"` on `:root` to invert ground, surface, hairline, `--tint-rgb`, and muted semantic accents simultaneously.

## 5. Visual Asset & Craft Guardrails

- **No Neon Saturation**: Keep all four semantic accents (`--steel`, `--sand`, `--sage`, `--mauve`) muted and calibrated separately for dark and light grounds so borders and tags remain legible without glowing.
- **Real Interactive 3D Over Static Mockups**: The hero stage and morphing device stage must render genuine interactive WebGL2/3D geometry or shaders—never static screenshots pretending to be a 3D viewport.
