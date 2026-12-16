# Template Card: `vermilion-scroll-timeline`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: Dark-first (`#000000` + `oklch(0.635 0.2334 27.96)` vermilion) with 4-state live theme polarity (`simple` / `dark` / `light` / `red`)
- **Motion Tier**: `scroll-choreographed` (CSS `view-timeline` pinned wipe, `14`-step glyph cycle, and boundary-attenuated canvas field)
- **Best Fit**: Engineering labs, telemetry observatories, kinetic studios, hardware R&D portals, and high-contrast editorial flagships
- **Do Not Use For**: Soft lifestyle/wellness brands, dense enterprise tables, multi-column e-commerce, or glassmorphic SaaS dashboards
- **Verified**: `2026-12-15` · Live CSS/DOM extraction (`--scale`, OKLCH 4-theme rules, `@supports (animation-timeline: view())`) + round-trip blind test on geothermal seismic observatory (`krafla_seismic.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --scale: calc(100vw / 1440);
  --gutter: calc(16 * var(--scale));
  --columns: 8;
  --background: #000000;
  --foreground: oklch(0.635 0.2334 27.96);
  --rule: oklch(0.2203 0.0849 24.47);
  --header-control-height: calc(28 * var(--scale));
  --chrome-font: 400 max(11px, calc(13 * var(--scale))) / 1 "JetBrains Mono", ui-monospace, monospace;
  --ease-snappy: cubic-bezier(0.23, 1, 0.32, 1);
  --ease-chrome: cubic-bezier(0.22, 1, 0.36, 1);
}
:root[data-theme="light"] {
  --background: #ffffff;
  --foreground: #000000;
  --rule: oklch(0.9219 0 0);
}
:root[data-theme="dark"] {
  --background: #000000;
  --foreground: #ffffff;
  --rule: oklch(0.2686 0 0);
}
:root[data-theme="red"] {
  --background: oklch(0.635 0.2334 27.96);
  --foreground: #000000;
  --rule: oklch(0.592 0.2076 27.8);
}
@media (max-width: 799px) {
  :root {
    --scale: calc(100vw / 375);
    --gutter: calc(8 * var(--scale));
    --columns: 4;
  }
}
```

- **Typography**: Editorial serif display (`Instrument Serif`, `400` + `400 italic`, `clamp(48px, calc(118 * var(--scale)), 138px)`, `line-height: 0.9`, `letter-spacing: -0.03em`) paired with grotesque sans (`Space Grotesk`, `400`/`500`) and monospace chrome (`JetBrains Mono`, `200`/`400`/`500`, uppercase `0.08em` tracking). Zero `700+` marketing bolding.
- **Grid & Hairlines**: `8`-column proportional desktop grid (`4`-column mobile) where every major band, row, and sidebar cell is separated strictly by `1px solid var(--rule)` with `0px` card border-radius.

## 2. Layout & Component Grammar

1. **Fixed Chrome Header**: Single-row fixed bar with a `13px` stepped glyph-strip mark on the left, inverted `aria-current="page"` active nav pill in the middle-right, and a 4-swatch `[data-set-theme]` polarity toggle (`simple`, `dark`, `light`, `red`) on the far right.
2. **Proportional 8-Column Hero**: Full-viewport hero with a `span 2` monospace telemetry metadata block bottom-left and a `span 6` oversized serif headline bottom-right over a boundary-attenuated canvas wave field.
3. **Split Pinned-Wipe Showcase**: `1fr / 1fr` split stage—left index rows invert (`background: var(--foreground); color: var(--background)`) on hover/selection; right detail panel transitions via `clip-path: inset(...)` using `--ease-chrome` and displays a 3-column hairline metric strip.
4. **Stepped Activity Stream**: Full-width 4-column tabular log rows with `1px solid var(--rule)` dividers and instant `0.15s` polarity inversion on hover.

## 3. Motion & Interaction

- **Scroll-Driven & Stepped Chrome**: Use `@supports (animation-timeline: view())` for scroll-pinned wipe reveals where supported, paired with `1.4s steps(14, end) infinite` glyph-strip cycling and `0.15s cubic-bezier(0.23, 1, 0.32, 1)` hover inversions.
- **Boundary-Attenuated Canvas**: Anchor canvas to its container via `ResizeObserver`; modulate wave amplitude with `sin(nx * PI)^2 * sin(ny * PI)` so strokes decay smoothly to zero at all edges with zero hard clipping.
- **Reduced Motion**: Freeze glyph-strip animation and collapse transition durations under `prefers-reduced-motion: reduce`.

## 4. Anti-Patterns (Hard Bans)

- Never use drop shadows, soft `12px+` rounded cards, or gradients on UI containers—authority comes strictly from `OKLCH` polarity contrast and `1px` rule geometry.
- Never hard-clip canvas waves at container boundaries or use `700+` font weights in display headings.

## 5. Blind-Test Prompt Skeleton

````
Build a single-page flagship web application for [BRAND] in the [DOMAIN] domain using the `vermilion-scroll-timeline` aesthetic:
- Palette & Grid: #000000 obsidian ground paired with oklch(0.635 0.2334 27.96) vermilion foreground and oklch(0.2203 0.0849 24.47) 1px rule lines, plus a live 4-swatch [data-theme] switcher (simple, dark, light, red); use proportional --scale: calc(100vw / 1440) across an 8-column desktop grid (4 columns below 800px).
- Typography & Top Bar: Pair Instrument Serif (400 regular and italic) oversized display headlines with Space Grotesk body copy and JetBrains Mono uppercase chrome; build a fixed top bar featuring a 14-step glyph-strip cycle and inverted active nav item.
- Hero & Split Stage: Create a full-viewport hero with bottom-left metadata and a ResizeObserver-anchored canvas wave field whose amplitude fades smoothly to zero at all four edges, followed by a split 1fr/1fr interactive index-and-preview stage with clip-path wipe transitions and 3-column metric readouts.
- Event Stream & Guardrails: Add a full-width tabular event stream with instant 0.15s polarity inversion on hover; honor prefers-reduced-motion: reduce and forbid drop shadows, rounded cards, or 700+ bold weights.
````
