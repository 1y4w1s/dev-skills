# Template: `industrial-modular`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Precision Modular Hardware Catalog (`#0f0e12 Obsidian Header + #e5e5e5/#f5f5f5 0px Matte Molded Trays + Orthographic Hardware Panels + Tactile Detent Switches`).
- **Best Fit**: Precision hardware products, modular instruments, audio/synth gear, industrial design catalogs, and developer hardware platforms.
- **Anti-Fit**: Soft lifestyle/wellness brands, long-form editorial essays, or rounded glassmorphism apps.
- **Motion Tier**: `static-editorial` (crisp `120ms–180ms` linear mechanical detents, OLED/readout switching, functional status LEDs, and clean spec-sheet modals; zero floaty parallax or decorative waveforms).

## 2. Design Tokens (Verified Property-Level)

### Achromatic Molded Trays & Functional Signal LEDs

| Token | Value | Role |
|---|---|---|
| `--surface-obsidian` / `--surface-black` | `#0f0e12` / `#000000` | Dark hardware header & full-bleed announcement band |
| `--surface-tray` / `--surface-matte` | `#e5e5e5` / `#f5f5f5` | Alternating matte molded hardware tiles |
| `--surface-white` | `#ffffff` | Flagship `2x2` module surface & spec modal |
| `--grey-300` / `--grey-600` / `--grey-1000` | `#b2b2b2` / `#767676` / `#272727` | Hairline seams, locked module ink & dark borders |
| `--signal-orange` / `--signal-blue` / `--signal-green` / `--signal-yellow` | `#f05a24` / `#0071bb` / `#006837` / `#fab413` | Strictly `6px–8px` status LEDs & active mode dots |

### Proportional `--client-width` Scale & Zero-Radius Geometry

- **Proportional Grid & Radius**: `--client-width: min(100vw, 1440px); --tile-padding: 1vw; --tile-border-radius: 0;` (`--tile-border-radius: calc(0.0255102 * var(--client-width))` on `<= 767px`); `--btn-min-click-area: 48px`.
- **Typography**: `Space Grotesk` (`300`, `400`, `500`) with strictly **lowercase** nav/module labels paired with `IBM Plex Mono` (`400`, `500`, `0.10em–0.14em` uppercase tracking) for serials and specs. Zero `700+` marketing bolding.

## 3. Structural Rhythm & Layout Geometry

1. **Multi-Column Dark Hardware Header**: `#0f0e12` bar with `7px` orange status LED, 4 grouped lowercase nav columns, and right-aligned serial hex badge.
2. **4-Column `1x1` + `2x2` Modular Hardware Grid**: Alternating `#e5e5e5` / `#f5f5f5` / `#ffffff` zero-radius cells anchored by a `2x2` flagship orthographic hardware panel with `48px` mode detent switches updating its embedded OLED readout.
3. **Interactive vs. Locked Module States**: Unlocked `1x1` modules open a crisp `1px`-bordered spec sheet modal on click; locked/reserved slots render with `cursor: default` and muted `--grey-600` labels.
4. **Full-Bleed Dark Announcement Band & Minimal Footer**: `#0f0e12` engineering statement band followed by a single-row serial footer.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Tactile Mechanical Detents**: Clicking mode buttons or unlocked tiles triggers instant `120ms–180ms linear` state flips—emulating physical switches rather than elastic bounce.
- **Interactive Spec Sheet Inspection**: Clicking any unlocked module opens a high-contrast `1px`-bordered spec modal without leaving the grid.
- **Reduced Motion**: Honor `prefers-reduced-motion: reduce` by collapsing transition durations while keeping all mode switches and modals functional.

## 5. Visual Asset & Craft Guardrails

- **No Gradients, Blur, or Decorative Oscilloscopes**: Never add glassmorphism, soft drop shadows, `border-radius > 0` on desktop tiles (`> 767px`), or gratuitous sci-fi waveform animations—let physical product geometry and crisp typography carry the hardware authority.
- **Signal Color Restraint**: Never flood cards or heroes with `#f05a24` or `#0071bb`; keep them strictly to `6px–8px` LEDs and small encoder accents.
