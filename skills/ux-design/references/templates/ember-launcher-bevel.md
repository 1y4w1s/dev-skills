# Template: `ember-launcher-bevel`

> updated 2026-12-15

## 1. Identity & Fit

- **Archetype**: Ember-Lit Tactile Launcher & Specular Hardware Bevel (`Obsidian Ground + Prismatic Crimson-Ember Halo + Interactive Command Window + Beveled Keycap Matrix`).
- **Best Fit**: Developer launchers, desktop-grade productivity tools, CLI/API control planes, avionics/hardware companion consoles, and AI command-palette flagships.
- **Anti-Fit**: High-key light editorial sites, long-form research papers, or flat minimalist monochrome portfolios.
- **Motion Tier**: `scroll-choreographed` (live keyboard-navigable command palette filtering, physical `translateY(2px)` tactile keycap depression with ember under-glow, and vertical alpha-masked stream scrolling).

## 2. Design Tokens (Verified Property-Level)

### Obsidian Ground, Ember Halo & Tactile Surfaces

| Token | Value | Role |
|---|---|---|
| `--bg` | `#07080a` | Primary deep obsidian canvas |
| `--window-bg` | `#111217` | Hero command-launcher window (`border-radius: 26px`) |
| `--card-bg` | `#121318` | Specular bento card surface (`border-radius: 18px`) |
| `--key-gradient` | `radial-gradient(75% 75% at 50% 91.9%, #17181d 0%, #0c0d10 100%)` | Physical beveled keycap top surface |
| `--ember` / `--ember-core` | `#ff6363` / `#ff4939` / `#ff4307` | Prismatic light beam, active LED dot, and keycap under-glow |
| `--ember-rim` | `rgba(255, 204, 199, 0.52)` | `0.5px` warm top-edge specular window highlight |
| `--fg` / `--muted` | `#f4f4f6` / `#8b8f9c` | Crisp primary labels & subdued metadata |

### Specular Elevation & Typography Triad

- **Ember Window Bloom**: `0 4px 40px 15px rgba(8, 9, 11, 0.9), 0 0 100px 20px rgba(255, 73, 57, 0.25), inset 0 0 15px 2px rgba(255, 73, 57, 0.18), inset 0 0.5px rgba(255, 204, 199, 0.52), inset 0 0 0 1px rgba(255, 255, 255, 0.08)`.
- **Tactile Keycap Bevels**: Resting keycap uses `0 1.5px 0.5px 2.5px rgba(0,0,0,0.4), inset 0 2px 1px 1px rgba(0,0,0,0.25), inset 0 1px 1px 1px rgba(255,255,255,0.2)`; active/lit keycap swaps to `#ff4307` outer bloom (`0 0 12px 5px rgba(255,67,7,0.14)`) + `translateY(2px)`.
- **Editorial-Technical Font Triad**: Tight display sans (`600` weight, `-0.035em` tracking) paired with **italic editorial serif** (`Instrument Serif`, `400 italic`, `#ffd0cc`) on a single hero keyword, and `JetBrains Mono` / `VT323` for keyboard shortcuts and status lines.

## 3. Structural Rhythm & Layout Geometry

1. **Prismatic Radial Light Beam**: Fixed `1100px × 680px` blurred (`42px`) dual-radial backdrop (`rgba(255, 73, 57, 0.24)` + subtle secondary violet `rgba(168, 130, 255, 0.14)`) illuminating the upper hero behind the launcher window.
2. **Hero Display + Interactive `26px`-Radius Command Window**: Centered headline with italic serif accent above a live searchable command palette (`720px` max-width) featuring a `>_` prompt bar, `↑ ↓ ENTER` badge, alpha-masked scrollable command list, and bottom status footer.
3. **Interactive Hardware Keycap Matrix**: Centered `20px`-radius tray (`#0b0c0f`) holding 6 physical beveled keycaps (`1..6`) that respond to both clicks and real keyboard number presses.
4. **3-Column Specular Bento Grid**: Three equal `18px`-radius cards lit strictly by `inset 0 1px rgba(255,255,255,0.09)` top-edge highlights and monospace `01 // ...` kickers.

## 4. Signature Interactive Mechanics (Required JS/CSS)

- **Live Keyboard-Navigable Launcher**: Bind `input` filtering, `ArrowUp`/`ArrowDown` selection, `Enter` execution, and global `⌘K` / `Ctrl+K` focus shortcut so the hero window behaves as a real command console.
- **Physical Keycap Press Sync**: Clicking a keycap or pressing `1–6` outside the input depresses that cap (`lit` class, `translateY(2px)` + ember glow) and immediately executes its paired command in the launcher footer.
- **Vertical Alpha-Masked Scroll Streams**: Apply `mask-image: linear-gradient(transparent, #000 18px calc(100% - 18px), transparent)` on scrollable command/log lists so overflowing items dissolve cleanly without hard clip lines.

## 5. Visual Asset & Craft Guardrails

- **No Flat Plastic Keycaps**: Keycaps must never be flat colored rectangles; always use the multi-stop `radial-gradient` dome + 4-layer `inset` bevel shadow stack.
- **Single-Keyword Serif Contrast**: Limit italic serif emphasis to 1–2 words in the hero H1—never mix serif into bento titles, shortcuts, or command rows.
