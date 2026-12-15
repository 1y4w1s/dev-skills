# Template: `spatial-curated-archive`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Warm-Paper Spatial Curated Archive (`Archival Paper Ground + Dual Polarity Toggle + Asymmetric 3-Slot Cluster Cards + 8-Dot Chromatic Filter + Inline Thumbnail Reveal`).
- **Best Fit**: Visual research libraries, architectural/material archives, design moodboard platforms, curatorial directories, and gallery-grade editorial collections.
- **Anti-Fit**: High-density SaaS dashboards, neon cyberpunk landing pages, or telemetry-heavy enterprise control planes.
- **Motion Tier**: `canvas-ambient` (spring-damped spatial card drift with `stiffness: 120, damping: 18, mass: 1.5`, `w-0` -> `w-16` `400ms` inline headline thumbnail reveals, and horizontal `fade-x-20` edge-masked tag rails).

## 2. Design Tokens (Verified Property-Level)

### Warm Paper & Dual-Polarity Neutral Ladder

| Token | Light Mode | Dark Mode | Role |
|---|---|---|---|
| `--bg-paper` | `#f7f5f3` | `#141414` | Primary warm archival paper / darkroom ground |
| `--bg-primary` | `#ffffff` | `#141414` | Base full-bleed page surface |
| `--bg-light-elevation` | `#fcfbfa` | `#212020` | Subtle elevated pill & toolbar surface |
| `--bg-elevation` | `#f2f1f0` | `#323131` | Secondary recessed chip & filter tray |
| `--bg-card` | `#ffffff` | `#212020` | Cluster & artifact card container |
| `--text-primary` | `#0d0d0d` | `#ffffff` | Crisp primary editorial & metadata ink |

- **15-Step Neutral Gray Ramp**: `#0d0d0d`, `#141414`, `#212020`, `#323131`, `#242424`, `#434242`, `#5a5a5a`, `#757575`, `#919191`, `#adadad`, `#d0cdcd`, `#dedede`, `#f2f1f0`, `#fcfbfa`, `#ffffff`.

### Glass Specular Rim, Soft Gallery Shadows & Type Scale

- **Glass Specular Rim (`inset-shadow-glass`)**: `inset 0 1px 1.5px 0 #ffffffb3` (light) / `inset 0 1px 1.5px 0 #ffffff0e` (dark).
- **Gallery Elevation**: `--shadow-small: 0 1px 8px 0 #0000000d`; `--shadow-medium: 0 2px 12px 0 #00000005, 0 4px 16px 0 #0000001a`.
- **Editorial-Technical Type Scale**: Clean geometric sans (`Oracle` / `Inter`) paired with `Basis Mono` / `JetBrains Mono` for counts, indices, and curator handles:
  - `--text-display-xxlarge`: `4.5rem` (`line-height: 0.8`, `letter-spacing: -0.03em`)
  - `--text-display-large`: `3rem` (`line-height: 1`, `letter-spacing: -0.03em`)
  - `--text-display`: `2rem` (`line-height: 1.1`, `letter-spacing: -0.03em`)
  - `--text-heading-large`: `1.625rem` (`line-height: 1.15`, `letter-spacing: -0.02em`)
  - `--text-heading`: `1.25rem` (`line-height: 1.15`, `letter-spacing: -0.02em`)
  - `--text-body`: `1rem` (`line-height: 1.4`, `letter-spacing: -0.02em`); `--text-body-small`: `0.875rem`; `--text-caption`: `0.75rem`.

## 3. Structural Rhythm & Layout Geometry

1. **Floating Glass Header + 8-Dot Color Search Pill**: Frosted pill header (`inset-shadow-glass` + `shadow-small`) with search bar, 8-dot chromatic spectrum filter trigger, and light/dark paper polarity toggle.
2. **Inline-Thumbnail Editorial Hero**: Tight-tracked display headline (`-0.03em`) with inline image slots that expand smoothly (`w-0` -> `w-16`, `400ms`) on hover or cycle.
3. **Edge-Masked Horizontal Category Rail**: Filter chips wrapped in `fade-x-20` horizontal alpha masks (`mask-image: linear-gradient(to right, transparent, #000 5%, #000 95%, transparent)`).
4. **Asymmetric 3-Slot Cluster Cards + Overlapping Avatar**: Multi-column gallery grid where each collection card stacks 3 image slots (`nth-2:flex-2` dominant center/middle frame) topped by a `-translate-y-1/2` circular curator avatar and monospace item count.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Spring-Damped Spatial Drift**: Interactive hover/drag or filter transitions use spring physics (`stiffness: 120, damping: 18, mass: 1.5`) rather than rigid linear easing; respect `prefers-reduced-motion: reduce`.
- **8-Dot Chromatic Filter & Live Polarity Flip**: Clicking any spectrum dot filters visible archive items by dominant tone, while the paper/darkroom toggle flips all `--bg-*` and `--text-*` variables cleanly without page reload.
- **Inline Thumbnail Reveal**: Editorial keyword spans expand an embedded `4rem` (`w-16`) rounded preview tile over `400ms` cubic-bezier without shifting surrounding line height.

## 5. Visual Asset & Craft Guardrails

- **No Pure `#000000` / Harsh Drop Shadows**: Keep dark mode grounded at `#141414` and light paper at `#f7f5f3` with soft `8px–16px` gallery shadows and `inset-shadow-glass` top highlights.
- **Curatorial Restraint**: Keep card captions minimal (collection title, curator handle, item count)—never clutter gallery frames with multi-line paragraphs or loud colored badges.
