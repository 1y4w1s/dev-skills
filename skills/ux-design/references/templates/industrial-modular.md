# Industrial Modular

- **Template ID**: `industrial-modular`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Alternating Dark/Light (`#0f0e12` hardware header & feature bands + `#e5e5e5` / `#f5f5f5` matte molded trays)
- **Motion Tier**: `static-editorial` (tactile state switches, hardware LED dots, and crisp modal/drawer transitions; zero floaty parallax)
- **Best Fit**: Precision hardware products, modular instruments, audio/synth gear, industrial design catalogs, developer hardware platforms
- **Do Not Use For**: Soft lifestyle/wellness brands, long-form editorial essays, dense SaaS analytics tables, rounded glassmorphism apps
- **Verified**: `2026-12-15` · blind-tested on precision marine & alpine meteorology hardware

## Visual Invariants & Tokens

```css
:root {
  --surface-white: #ffffff;
  --surface-matte: #f5f5f5;
  --surface-tray: #e5e5e5;
  --surface-obsidian: #0f0e12;
  --surface-black: #000000;
  --grey-200: #cccccc;
  --grey-300: #b2b2b2;
  --grey-400: #a1a7af;
  --grey-600: #767676;
  --grey-700: #7f7f7f;
  --grey-900: #4d4d4d;
  --grey-1000: #272727;
  /* Functional indicator dots only — never large decorative fills */
  --signal-orange: #f05a24;
  --signal-blue: #0071bb;
  --signal-green: #006837;
  --signal-red: #b81d13;
  --signal-yellow: #fab413;
  --client-width: min(100vw, 1440px);
  --header-height: calc(0.0816327 * var(--client-width));
  --space-xs: calc(0.0051 * var(--client-width));
  --space-xl: calc(0.0459 * var(--client-width));
  --tile-padding: 1vw;
  --tile-border-radius: 0;
  --btn-min-click-area: 48px;
  --font-sans: 'Space Grotesk', system-ui, sans-serif;
  --font-mono: 'IBM Plex Mono', monospace;
}

@media (max-width: 767px) {
  :root {
    --header-height: calc(0.183673 * var(--client-width));
    --tile-padding: 2vw;
    --tile-border-radius: calc(0.0255102 * var(--client-width));
  }
}
```

- **Typography**: `Space Grotesk` (`300`, `400`, `500`) paired with `IBM Plex Mono` (`400`, `500`). Navigation labels and quiet UI controls stay strictly lowercase; hardware announcements, serial tags, and engineering specs use wide-tracked uppercase (`letter-spacing: 0.12em` to `0.18em`). Avoid `700+` heavy display weights.
- **Chromatic Discipline**: 95% achromatic (`#000000`, `#0f0e12`, `#272727`, `#e5e5e5`, `#f5f5f5`, `#ffffff`). High-chroma accents (`#f05a24`, `#0071bb`, `#006837`, `#b81d13`, `#fab413`) appear strictly as `6px–8px` status LEDs, active switch indicators, or single-line hardware badges.

## Layout & Component Grammar

- **Structured Dark Header**: Full-width `#000000` / `#0f0e12` bar at `--header-height` containing left brand wordmark, 4 grouped navigation columns with `1px` wireframe icons (`stroke-width: 1.25`), secondary-language/locale block, and right geometric hex emblem.
- **4-Column Modular Hardware Grid**: Alternating `#e5e5e5` and `#f5f5f5` tactile molded tray cells arranged in a 4-column desktop grid (`1x1` standard tiles + `2x2` flagship anchor tile; collapses to 2 columns at `<= 767px`). Desktop tiles use `border-radius: 0` with crisp `1px` hairline seams or `--tile-padding` gaps.
- **Unlocked vs. Locked Tile States**: Interactive modules render as `<button>`/`<a>` with `min-height: var(--btn-min-click-area)` and subtle surface/LED feedback; placeholder or locked spec modules use `cursor: default` with muted `--grey-600` labeling and zero hover lift.
- **Full-Bleed Dark Spec Band & Minimal Footer**: Full-bleed `#0f0e12` band for flagship telemetry/announcements between light modular trays, followed by a single-row minimalist footer with region `<select>` and underline-hover links.

## Motion & Interaction

- **Tactile State Switching**: Instant or crisp `120ms–180ms` linear/stepped transitions on switch toggles, LED indicators, and modal spec sheets—emulating physical mechanical detents rather than elastic bounce.
- **Interactive Module Inspection**: Clicking an unlocked module tile opens a clean high-contrast spec modal or inline bench telemetry readout without leaving the grid context.
- **Reduced Motion (`prefers-reduced-motion: reduce`)**: Disable telemetry polling animations and transition durations; keep all spec modals and LED states immediately readable.

## Anti-Patterns (Hard Bans)

- Never apply gradients, glassmorphism blur, or soft drop shadows to modular hardware tiles.
- Never use `#f05a24`, `#0071bb`, or other signal colors as full card backgrounds or large hero washes.
- Never mix rounded desktop cards (`border-radius > 0` above `767px`) or heavy `700+` marketing headlines into the grid.
- Never give locked/static spec tiles pointer cursors or hover lift animations.

## Blind-Test Prompt Skeleton

````
Design and build a standalone responsive showcase page for [BRAND] in the [DOMAIN] domain using the industrial-modular visual grammar: alternate #0f0e12/#000000 dark hardware bands with #e5e5e5/#f5f5f5 matte molded trays driven by a --client-width proportional spacing scale, 0px desktop tile border-radius (2.55vw on <=767px), and 48px minimum click targets. Use Space Grotesk (300/400/500) with lowercase navigation labels alongside IBM Plex Mono (400/500) wide-tracked uppercase hardware specs and telemetry tags, reserving [PRIMARY_ACCENT] (#f05a24) and companion signal hues (#0071bb, #006837) strictly for small status LEDs and active switch indicators. Build a structured dark header with 4 grouped nav columns and 1px wireframe icons, a 4-column modular grid mixing 1x1 tiles and a 2x2 flagship tile (collapsing to 2 columns on mobile) with distinct interactive <button> tiles versus locked cursor:default tiles, an interactive module spec modal plus live bench telemetry readout, a full-bleed dark announcement band, and a single-row footer with region selector.
````
