# Chinese Tech Editorial

- **Template ID**: `chinese-tech-editorial`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Light Gallery (`#ffffff` / `#fafafa` / `#f5f5f5` clean canvas with `#181e25` dark slate visual console & multi-line pure accents)
- **Motion Tier**: `scroll-choreographed` (product-line aura switching, smooth stage transitions, subtle card lift)
- **Best Fit**: Chinese & bilingual AI labs, robotics/photonics startups, foundational research teams, multi-product developer platforms
- **Do Not Use For**: Dark-only gothic/gaming promos, classical heritage museums, dense enterprise ERP tables, monochrome brutalist blogs
- **Verified**: `2026-12-15` · blind-tested on solid-state LiDAR & industrial spatial perception

## Visual Invariants & Tokens

```css
:root {
  --bg-canvas: #ffffff;
  --bg-subtle: #fafafa;
  --bg-surface: #f5f5f5;
  --bg-muted: #f4f4f5;
  --ink-primary: #171717;
  --ink-slate: #181e25;
  --ink-secondary: #262626;
  --ink-tertiary: #666666;
  --ink-muted: #86909c;
  --border-light: #e8eaed;
  --border-mid: #c9cdd4;

  /* Product-line functional accents — dots, auras, and active waveforms only */
  --accent-coral: #ef4d3e;
  --accent-azure: #0094fc;
  --accent-emerald: #04b54b;
  --accent-amber: #ff8d28;

  --radius-pill: 9999px;
  --radius-card: 20px;
  --radius-inner: 12px;
  --radius-btn: 8px;

  --font-serif: 'Libre Baskerville', Georgia, serif;
  --font-display: 'Outfit', 'Noto Sans SC', sans-serif;
  --font-sans: 'Noto Sans SC', 'DM Sans', 'PingFang SC', sans-serif;
  --font-mono: 'JetBrains Mono', monospace;
  --max-w: 1320px;
}
```

- **Bilingual Typography Quartet**: Pair clean Chinese humanist sans (`Noto Sans SC` / `PingFang SC`) and geometric display (`Outfit`) with an italic English serif accent (`Libre Baskerville`) inside the hero headline and `JetBrains Mono` for technical parameters, dates, and latency badges.
- **Chromatic Discipline**: Keep 90%+ of the viewport gallery-white (`#ffffff`, `#fafafa`, `#f5f5f5`) with `#171717` / `#181e25` ink. Reserve the 4 pure product-line hues (`#ef4d3e`, `#0094fc`, `#04b54b`, `#ff8d28`) strictly for `7px–10px` category dots, soft blurred stage auras (`opacity: 0.16`), and active telemetry waveforms.

## Layout & Component Grammar

- **Translucent Sticky Header**: `68px` height, `rgba(255, 255, 255, 0.88)` + `backdrop-filter: blur(16px)`, `1px` light hairline border, 4 concise nav links, and a `#171717` `9999px` pill CTA.
- **Editorial Hero & Switchable Product Stage**: Eyebrow pill (`#f5f5f5`), mixed-script display headline (`clamp(2.4rem, 4.8vw, 3.85rem)`), dual pill actions, and a `24px`-radius `#fafafa` stage containing product-line switcher pills, 3-box spec grid, and an embedded `#181e25` dark viewport for live waveform/stream visualization.
- **4-Column Flagship Matrix**: Four equal `20px`-radius `#fafafa` cards (`repeat(4, 1fr)`, collapsing to `2` then `1` column) each anchored by a single colored product-line dot and mono category pill; clicking a card syncs and scrolls to the hero stage.
- **Hairline Research Feed**: Full-width `1px solid #e8eaed` row list (`140px` mono date + flexible title + right-aligned category pill) with subtle `#fafafa` row hover; label sample entries explicitly as illustrative notes with external standard links (e.g., NIST/ISO), and apply `text-wrap: balance` on display headlines to prevent mobile orphan characters.

## Motion & Interaction

- **Synchronized Product-Line Switching**: Clicking either hero switcher pills or 4-column matrix cards updates the stage aura color, spec boxes, modal metric labels (never `Metric A/B` placeholders), and SVG waveform stroke smoothly (`200ms–350ms`).
- **Console Direct Manipulation**: Include a `>=44px` integration-gain slider inside the `#181e25` console that scales the SVG waveform and updates SNR live, keeping scientific units consistent (`µg/L`, `µL/min`).
- **Subtle Card Lift**: Limit card hover feedback to `-2px` translateY and `#ffffff` background shift—no heavy drop shadows.
- **Reduced Motion (`prefers-reduced-motion: reduce`)**: Disable smooth scroll and transition durations while keeping all product-line switching instant.

## Anti-Patterns (Hard Bans)

- Never fill entire flagship cards or hero sections with saturated `#ef4d3e`, `#0094fc`, `#04b54b`, or `#ff8d28` backgrounds.
- Never replace `9999px` pill CTAs and `16px–20px` rounded cards with sharp `0px` brutalist boxes.
- Never mix classical scroll/seal ornaments into this modern bilingual research-lab aesthetic.
- Never omit the monospace spec/date layer on technical metrics and research feed rows.

## Blind-Test Prompt Skeleton

````
Design and build a standalone responsive flagship showcase page for [BRAND] in the [DOMAIN] domain using the chinese-tech-editorial visual grammar:
- Ground & Surface: Gallery white (#ffffff, #fafafa, #f5f5f5) with #171717/#181e25 ink, 9999px pill CTAs, 20px rounded flagship cards, and 12px inner spec boxes across a 1320px max-width container.
- Type & Accent: Pair Noto Sans SC and Outfit with italic Libre Baskerville accents in the hero headline and JetBrains Mono for technical specs and dates, reserving [PRIMARY_ACCENT] (#0094fc) and companion line hues (#ef4d3e, #04b54b, #ff8d28) strictly for 8px product dots, subtle blurred stage auras, and active waveforms inside a #181e25 dark preview panel.
- Layout & Interaction: Build a 68px translucent sticky header, an editorial hero with an interactive 4-line product switcher stage, a 4-column flagship matrix that syncs back to the hero stage on click, a hairline-divided research feed with date/title/category pills, and a clean #fafafa footer.
````
