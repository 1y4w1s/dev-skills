# Ember Launcher Bevel

## 1. Header Metadata

- **Template ID**: `ember-launcher-bevel`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Obsidian dark (`#07080a`) with Ember Coral (`#ff6363` / `#ff4939`) and secondary Frost (`#56c2ff`)
- **Motion Tier**: `scroll-choreographed`
- **Best Fit**: Developer launchers, CLI/API control planes, local AI node orchestrators, keyboard-first productivity suites, hardware macro decks
- **Do Not Use For**: Editorial long-form magazines, high-key white minimalist galleries, pastel consumer storefronts
- **Verified**: 2026-12-15 · Reforged & blind-tested on `Kinetic Shell` (local GPU cluster launcher)

## 2. Visual Invariants & Tokens

```css
:root {
  --bg-obsidian: #07080a;
  --bg-surface: rgba(255, 255, 255, 0.04);
  --bg-elevated: rgba(255, 255, 255, 0.07);
  --ink-primary: #ffffff;
  --ink-secondary: rgba(255, 255, 255, 0.62);
  --ink-muted: rgba(255, 255, 255, 0.38);
  --ember-core: #ff6363;
  --ember-halo: #ff4939;
  --frost-accent: #56c2ff;
  --border-hairline: rgba(255, 255, 255, 0.10);
  --border-ember: rgba(255, 99, 99, 0.38);
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-serif: 'Instrument Serif', Georgia, serif;
  --font-mono: 'JetBrains Mono', ui-monospace, monospace;
  --radius-lg: 16px;
  --radius-xl: 20px;
  --radius-xxl: 24px;
}
```

- **Rounding Ladder**: Strict stepped radii (`4px` / `6px` / `8px` / `12px` / `16px` / `20px` / `24px`) — `24px` reserved for the hero command palette shell, `14px` for physical beveled keycaps, `999px` for header pills.
- **Typography Triad**: `Inter` (`600` semi-bold) for hero headlines (`clamp(44px, 6.2vw, 76px)`, `-0.04em` tracking), `Instrument Serif` italic (`400`) in `#ff6363` for the single focal verb/noun accent, and `JetBrains Mono` (`11px–12px`) for command latencies and keycap legends.
- **Ember Ambient Halo**: Top-centered radial glow (`rgba(255, 73, 57, 0.24)`) behind the hero headline and launcher shell; zero flat gray drop shadows.

## 3. Layout & Component Grammar

- **72px Obsidian Header**: `1px` bottom hairline, brand gem with inset specular highlight, muted nav links, and `⌘K` focus pill.
- **Centered Hero + Interactive `24px` Command Palette**:
  - Single-column centered hero (`max-width: 14ch` H1) feeding directly into a `max-width: 720px` interactive launcher shell (`24px` radius, `inset 0 1px 0 rgba(255,255,255,0.14)` top bevel, and `0 0 90px -15px rgba(255,73,57,0.35)` ember underglow).
  - Live filterable command rows with `2px` `#ff4939` left active bar and `#56c2ff` latency metrics.
- **2-Column Tactile Macro Deck (`1fr 1fr`)**: Left panel houses a `4x2` grid of physical `radial-gradient` beveled keycaps (`0 8px 0 #050608` key skirt + `translateY(5px)` press travel, with one ember-lit primary key); right panel streams live daemon dispatch logs.

## 4. Motion & Interaction

- **NightRider Scanner Line**: `2px` `#ff4939 -> #ff6363` gradient bar sweeping across the top of the command palette (`3.2s ease-in-out infinite`).
- **Physical Keycap Travel**: Clicking any beveled keycap depresses it `5px` (`box-shadow` skirt compresses from `8px` to `3px`) and logs the command immediately.
- **Keyboard-First Dispatch**: `⌘K` / `Ctrl+K` focuses the palette input; `↑`/`↓`/`Enter` navigates and dispatches commands without touching the mouse.
- **`prefers-reduced-motion` Fallback**: Halts the `nightRider` scanner animation while preserving full keyboard navigation and keycap press mechanics.

## 5. Anti-Patterns (Hard Bans)

- **Never use flat 2D rectangles for keycaps** — keycaps must have top `radial-gradient` sheen, `1px` top highlight, and bottom `8px` physical skirt shadow.
- **Never scatter ember glow across every card** — concentrate `#ff4939` lighting on the top ambient halo, active scanner line, and focal keycap.
- **Never render a static non-interactive screenshot of a command palette** — the palette must filter and dispatch live.
- **Enforce semantic listbox structure and keyboard parity** — render `#cmdList` as `role="listbox"` with direct `button[role="option"]` children synced to a `role="combobox"` input via `aria-activedescendant`, and label shortcuts cross-platform (`Ctrl+K / ⌘K`).
- **Bind global keycap dispatch and scrollable logs** — map `F1–F8` keycaps globally (`preventDefault`, skipped when modals are open), stack palette rows cleanly at `<=600px`, and give overflow dispatch logs `tabindex="0"` + `role="log"` + `aria-label`.

## 6. Blind-Test Prompt Skeleton

````
Build an obsidian-dark (`#07080a`) developer launcher flagship page for [BRAND], a [DOMAIN] platform:
- Palette & Surface: Pair Ember Coral (`#ff6363` / `#ff4939`) radial ambient halos with Frost Cyan (`#56c2ff`) telemetry and `rgba(255,255,255,0.10)` hairlines.
- Hero & Command Palette: Center the hero (`Inter` `600` tight headline with one italic `Instrument Serif` keyword in `#ff6363`) above an interactive `24px`-radius command palette (`⌘K` focusable, `↑`/`↓`/`Enter` navigable, `2px` sweeping `nightRider` ember scanner bar, and live filterable command rows).
- Tactile Keycaps & Reduced Motion: Place a `2-column` section pairing a `4x2` grid of physical `radial-gradient` beveled keycaps (`8px` dark key skirt with `5px` active press travel and one ember-lit primary key) against a live monospace dispatch log, with a `prefers-reduced-motion` fallback that pauses the scanner sweep while preserving all keyboard and keycap interactions.
````
