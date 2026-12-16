# Template Card: `olive-lime-telemetry`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: Deep olive-slate (`#282c20`) + warm bone (`#f4f4ed`) dual-polarity with electric neon lime (`#d2ff00`)
- **Motion Tier**: `canvas-ambient` (fluid `1728px` root scaling, damped 3D topographic contour canvas, `0.75s` elliptical `clip-path` reveals, and split-text button lifts)
- **Best Fit**: Motorsport & aerospace telemetry flagships, autonomous robotics/drone labs, performance wearables, and kinetic brand portals
- **Do Not Use For**: Calm archival galleries, dense enterprise tables, or minimalist monochrome legal/documentation sites
- **Verified**: `2026-12-15` · Live CSS/DOM token extraction (`--fluid-font`, `[data-nav-theme]`, elliptical `clip-path` reveals) + round-trip blind test (`vortex_aero.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --fluid-container: clamp(992px, 100vw, 1920px);
  --fluid-font: calc(var(--fluid-container) / 1728 * 16);
  --color--dark-green: #282c20;
  --color--lime: #d2ff00;
  --color--lime-off: #b2c73a;
  --color--white: #f4f4ed;
  --color--cream: #efefe5;
  --color--black: #111112;
  --color--dark-green-tint-1: #3b3c38;
  --color--dark-green-tint-2: #535450;
  --color--green-off-white-1: #dde1d2;
  --color--green-off-white-2: #b4b8a5;
  --color--orange: #ff6b00;
  --ease-mask: cubic-bezier(0.65, 0.05, 0, 1);
}
```

- **Typography**: Condensed variable display sans (`Mona Sans Variable` / `Space Grotesk`, `wght 660`, uppercase, `line-height: 0.906`, `letter-spacing: -0.0625rem`) contrasted with italic serif/script (`Instrument Serif` / `Brier`, `1.12em`, `line-height: 0.83`) for `<strong>` punch keywords, and `JetBrains Mono` (`0.72rem`, `0.08em–0.14em` uppercase) for coordinates and telemetry.

## 2. Layout & Component Grammar

1. **Theme-Flipping Sticky Header (`[data-nav-theme="light"|"dark"]`)**: Transparent top bar with rotating emblem, frosted pill mid-nav (`rgba(17, 17, 18, 0.42)` + `blur(12px)`), and split-text pill CTA that flips ink color automatically across olive, bone, and lime bands.
2. **Topographic 3D Hero + Floating Telemetry Card**: Full-viewport `#282c20` stage with interactive 3D elevation isolines + wireframe craft, anchored by bottom-left condensed/serif H1 and bottom-right 3-metric telemetry card.
3. **Warm Bone Dual-Envelope Split Band**: `#f4f4ed` section featuring two side-by-side panels whose radial masks morph on hover (`clip-path: ellipse(100% 50% at 50% 50%)` -> `ellipse(78% 50% at 50% 50%)`).
4. **Chamfered Hardware Vault + Electric Lime Marquee Footer**: 4-column `45deg` notched-corner cards (`polygon(1.25rem 0, ...)`) with `ellipse(130% 130% at 50% 0%)` hover reveals, followed by a full-bleed `#d2ff00` marquee footer.

## 3. Motion & Interaction

- **Dual-Line Split-Text Kinetic Button**: Wrap button labels in an `overflow: hidden` `1.15em` mask with `text-shadow: 0 1.15em 0 currentColor`; translate `Y(-1.15em)` over `0.5s cubic-bezier(0.65, 0.05, 0, 1)` on hover.
- **Scroll-Driven Nav Polarity Flip**: Track section bounds via `IntersectionObserver` and toggle `[data-nav-theme]` smoothly over `0.75s`.
- **Damped 3D Topographic Canvas**: Lerp pointer coordinates (`0.05` damping) and attenuate isoline stroke opacity smoothly near container edges; honor `prefers-reduced-motion: reduce`.

## 4. Anti-Patterns (Hard Bans)

- Never use pure `#000` or `#0a0a0f` cyberpunk black as the primary ground—keep it strictly warm olive-slate (`#282c20`) paired with warm bone (`#f4f4ed`).
- Reserve italic serif/script `<strong>` accents strictly for 1–2 punch words per display headline—never inside telemetry tables or body copy.

## 5. Blind-Test Prompt Skeleton

````
Build a single-page flagship web application for [BRAND] in the [DOMAIN] domain using the `olive-lime-telemetry` aesthetic:
- Palette & Type: #282c20 deep olive-slate primary ground, #f4f4ed warm bone contrast bands, and #d2ff00 electric neon lime primary CTAs and closing marquee footer; use 1728px-anchored fluid root scaling and pair condensed uppercase display sans headlines with contrasting italic Instrument Serif punch keywords and JetBrains Mono telemetry labels.
- Header & Hero: Include a sticky [data-nav-theme] header with a frosted pill mid-nav and dual-line text-shadow split-text CTA, plus a full-viewport hero with a damped boundary-attenuated 3D topographic isoline canvas and 3-metric telemetry card.
- Bands & Guardrails: Add a #f4f4ed dual-panel section with elliptical clip-path hover morphing and a 4-column chamfered-corner card vault above the #d2ff00 footer; honor prefers-reduced-motion: reduce and avoid pure #000 cyberpunk grounds.
````
