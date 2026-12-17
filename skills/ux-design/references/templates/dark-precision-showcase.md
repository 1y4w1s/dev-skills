# Dark Precision Showcase

- **Template ID**: `dark-precision-showcase`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Dark Obsidian (`#08090a` canvas with 4-step dark elevation ladder `#08090a` → `#0f1011` → `#141516` → `#191a1b`)
- **Motion Tier**: `scroll-choreographed` (cursor-tracked radial hairline shine, frosted header, smooth stage switching, zero floaty parallax)
- **Best Fit**: Flagship tech product launches, developer tools, AI platforms, precision scientific/biotech instruments, spatial computing showcases
- **Do Not Use For**: Light-first editorial magazines, playful consumer e-commerce, high-density legacy CRUD tables, warm organic lifestyle brands
- **Verified**: `2026-12-15` · blind-tested on cryo-resolution spatial proteomics instrumentation

## Visual Invariants & Tokens

```css
:root {
  --header-height: 72px;
  --header-bg: rgba(11, 11, 11, 0.8);
  --header-blur: 20px;
  --header-border: rgba(255, 255, 255, 0.08);
  --page-max-width: 1024px;
  --prose-max-width: 624px;
  --page-padding-inline: 24px;

  --color-bg-level-0: #08090a;
  --color-bg-level-1: #0f1011;
  --color-bg-level-2: #141516;
  --color-bg-level-3: #191a1b;
  --color-bg-marketing: #010102;
  --color-bg-translucent: rgba(255, 255, 255, 0.05);

  --color-border-primary: #23252a;
  --color-border-translucent: rgba(255, 255, 255, 0.05);
  --color-border-translucent-strong: rgba(255, 255, 255, 0.08);

  --color-text-primary: #f7f8f8;
  --color-text-secondary: #d0d6e0;
  --color-text-tertiary: #8a8f98;
  --color-text-quaternary: #62666d;

  --color-accent: #7170ff;
  --color-accent-hover: #828fff;
  --color-brand-bg: #5e6ad2;
  --color-button-invert-bg: #e5e5e6;
  --color-button-invert-hover: #ffffff;

  --radius-6: 6px;
  --radius-8: 8px;
  --radius-12: 12px;
  --radius-16: 16px;
  --radius-rounded: 9999px;

  --ease-out-quart: cubic-bezier(0.165, 0.84, 0.44, 1);
  --ease-out-expo: cubic-bezier(0.19, 1, 0.22, 1);
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: 'IBM Plex Mono', ui-monospace, monospace;
}
```

- **Typography**: `Inter` (`400` normal, `510` medium, `590` semibold) paired with `IBM Plex Mono` (`400`, `500`) for telemetry/status tags. Display headings (`--title-4` to `--title-9`, `2rem–4.5rem`) use `-0.022em` to `-0.025em` tight tracking, `1.0–1.125` line-height, and a subtle top-to-bottom silver gradient fill (`#ffffff` → `#b7bcc6`).
- **Elevation Without Drop Shadows**: Keep `--shadow-none` on structural cards; separate hierarchy strictly via the 4-step `#08090a` → `#0f1011` → `#141516` → `#191a1b` luminance ladder and `1px` `rgba(255,255,255,0.08)` hairline borders.

## Layout & Component Grammar

- **Frosted Sticky Header**: Full-width `72px` header with `rgba(11, 11, 11, 0.8)` background, `backdrop-filter: blur(20px)`, `1px solid rgba(255, 255, 255, 0.08)` bottom hairline, inverted `#e5e5e6` primary CTA, and translucent ghost secondary action.
- **Atmospheric Hero & Masked Product Stage**: Top-edge radial atmospheric glow (`rgba(113, 112, 255, 0.14)` fading into `#08090a`), eyebrow status pill, tight-tracked display title, `--prose-max-width: 624px` subtitle, dual action buttons, and a wide interactive product stage whose bottom edge dissolves into `#08090a` via a `linear-gradient` mask.
- **12-Column Asymmetric Bento Grid**: Mix `span 6` and `span 12` (2-column split) cards on `--color-bg-level-1` (`#0f1011`, `border-radius: 16px`), each housing a live miniature UI vignette (`#141516` recessed box with interactive chips, status rows, or sliders).
- **4-Column Metric Strip & 5-Column Footer**: Hairline-divided `1px` metric grid (`gap: 1px` over `--color-border-translucent-strong`) followed by a `#010102` 5-column footer.

## Motion & Interaction

- **Cursor-Tracked Hairline Shine**: Track `pointermove` per Bento card to update `--mask-x` and `--mask-y`, revealing a `1px` radial border highlight (`mask-composite: exclude`) tinted with `--color-accent-hover` (`#828fff`) only around the cursor.
- **Interactive Stage & Micro-Vignette Controls**: Allow direct stage-tab switching in the hero console and live interactive controls inside Bento vignettes (channel chips, focal sliders) with `150ms–250ms` `--ease-out-quart` transitions.
- **Reduced Motion (`prefers-reduced-motion: reduce`)**: Collapse transition durations to `0.01ms` and disable smooth scrolling while preserving all interactive state updates.

## Anti-Patterns (Hard Bans)

- Never use heavy blur drop shadows or neon outer glows around Bento cards; rely on the 4-step luminance ladder and `1px` hairline borders.
- Never apply `700+` heavy bold display weights or loose positive tracking on hero headlines.
- Never fill large card surfaces with saturated `#7170ff` / `#5e6ad2` backgrounds; keep accents confined to `1px` border shines, focus rings, active chips, and `6px` status dots.
- Never leave Bento cards as static marketing copy without an embedded interactive or structural UI vignette.
- Never omit axis labels, units, or illustrative disclosures on trace canvases; allow `.slider-row` controls to wrap cleanly on `<=640px` viewports and avoid absolute claims like "zero crosstalk" or "live" over illustrative data.

## Blind-Test Prompt Skeleton

````
Design and build a standalone responsive flagship showcase page for [BRAND] in the [DOMAIN] domain using the dark-precision-showcase visual grammar:
- Ground & Elevation: Canvas in #08090a with a 4-step dark elevation ladder (#08090a, #0f1011, #141516, #191a1b), zero drop shadows, and 1px rgba(255,255,255,0.08) hairline borders.
- Type & Accent: Inter (400/500/600) with tight -0.022em to -0.025em display tracking and a silver top-to-bottom text gradient on the hero headline alongside IBM Plex Mono (400/500) for telemetry readouts, reserving [PRIMARY_ACCENT] (#7170ff) strictly for subtle top radial glow, active chips, 6px status dots, and cursor-tracked 1px border shines.
- Layout & Interaction: Build a 72px frosted sticky header (backdrop-filter: blur(20px)), an atmospheric hero with an inverted #e5e5e6 primary CTA and an interactive multi-stage product console whose bottom edge fades into #08090a, a 12-column Bento grid with pointermove radial mask-composite border shines and live miniature UI vignettes, a 1px-divided metric strip, and a 5-column #010102 footer.
````
