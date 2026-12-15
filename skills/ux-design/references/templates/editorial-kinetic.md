# Template Card: `editorial-kinetic`

- **Template ID**: `editorial-kinetic`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Cool off-white daylight (`#f0f1fa`) with electric cobalt state-flip (`#1a2ffb`)
- **Motion Tier**: `canvas-ambient` (WebGL/Canvas hero backdrop + kinetic hover/scroll reveals)
- **Best Fit**: Creative studios, architectural/industrial hardware, spatial audio, flagship brand showcases
- **Do Not Use For**: Dense SaaS dashboards, data-heavy tables, multi-column e-commerce catalogs, CRUD tools
- **Verified**: `2026-12-14` · Round-trip blind test on Copenhagen architectural acoustics studio (`nordform_acoustics.html`, `check_web_app.py` PASS + screenshot verified)

## 1. Visual Invariants & Tokens

### Color Palette & State Flip
```css
:root {
  --color-off-white: #f0f1fa;
  --color-dark-white: #e4e6ef;
  --color-white: #ffffff;
  --color-black: #000000;
  --color-grey-blue: #2b2e3a;
  --color-blue: #1a2ffb;
  --header-color: #0016ec;
  --color-dark-blue: #071bdf;
  --color-green: #c1ff00;
  --color-red: #ff4c41;
  --color-purple: #8832f7;
}
```
- **Header State Flip**: Fixed header text/controls default to `#000000` (with `#0016ec` accent) and transition (`color 0.25s`) to `#ffffff` when `html.is-blue-bg` or menu-open state is active.
- **Surface Hierarchy**: Base canvas `#f0f1fa`, secondary recessed surface `#e4e6ef`, deep contrast anchor `#2b2e3a` / `#000000`.

### Typography & Fluid Scale
- **Primary Sans**: `'Aeonik', 'Space Grotesk', system-ui, sans-serif` — weights `400`, `500`, `400 italic` only (**zero `700` bold**).
- **Mono Metadata**: `'IBM Plex Mono', monospace` — weights `400`, `500` (plus optional `400` display mono).
- **Fluid Scale**:
  - Eyebrow / project meta line: `0.9vw` (min `11px`), uppercase, mono.
  - Hero statement (`#hero-title`): `2.5vw` (min `22px`), `line-height: 1.1`, `font-weight: 400`.
  - Showcase item title: `3vw` (min `24px`), `height: 1em`, `overflow: hidden` (for vertical kinetic line-mask).
  - Featured section display headline: `8vw` (min `48px`), `letter-spacing: -0.02em`, `line-height: 0.95`.

### Grid, Spacing & Breakpoints
- **12-Column CSS Grid**: `--grid-gap: 2vw` (mobile `4vw`).
- **Fluid Viewport Padding**: `--base-padding-x: max(5vw, 40px)`, `--base-padding-y: clamp(30px, 4vw, 50px)`.
- **Border Radius Scale**: `--global-border-radius: 20px` (desktop) -> `15px` (cards/tablet) -> `10px` (mobile).
- **Breakpoints**: `1000px` (compact grid), `812px` (mobile stack), `560px` (tight phone), `min-aspect-ratio: 21/9` (ultrawide clamp), `@media (hover: hover)` (pointer-only hover states).

## 2. Layout & Component Grammar

- **Fixed Header**: Minimalist single row (`max(5vw, 40px)` inset) — wordmark left, compact pill CTA + menu toggle right; no multi-link navbar clutter.
- **Asymmetric Hero**: 12-col grid where `#hero-title` (`2.5vw`) sits offset at `grid-column: 4 / span 5`, paired with an ambient full-bleed canvas/visual stage and a single subtle scroll prompt.
- **Staggered 2-Up Showcase Grid**: `.project-item` spans `grid-column: span 6`, aspect box `padding-top: 65%`, `border-radius: 15px`, `overflow: hidden`, with alternating vertical rhythm (`margin-top: 5em` to `10em` offset on even columns). Below `812px`, collapse to `grid-column: span 12`.
- **Pill CTAs**: `border-radius: 5.3125em` to `6.25em`, `height: 3.2em` to `3.375em`, mono/sans `500` label, resting subtle border/fill, hover transitions to `#1a2ffb` background + `#ffffff` text using `cubic-bezier(0.35, 0, 0, 1)` over `0.5s`.
- **Editorial Interlude & Footer**: Full-width `#1a2ffb` or `#000000` state-flip band with `8vw` display statement, followed by minimal 3-column mono footer.

## 3. Motion & Interaction

- **Ambient Canvas Hero**: Lightweight continuous geometric/particle or shader-like 2D/WebGL loop behind hero typography; zero blocking preloader.
- **Line-Mask & Reveal**: `overflow: hidden` `1em` title wrappers translate `Y(100% -> 0)` on hover/intersection with `cubic-bezier(0.35, 0, 0, 1)`.
- **Reduced Motion**: Under `@media (prefers-reduced-motion: reduce)`, freeze ambient canvas to a single static frame and disable transform transitions.

## 4. Anti-Patterns (Hard Bans)

- **No `font-weight: 700` or `800`**: Visual authority comes from `2.5vw–8vw` scale contrast and `400`/`500` weights, never heavy bolding.
- **No Dense Card Grids**: Never exceed 2 columns in showcase sections; never pack >3 data points inside a showcase card.
- **No Unprompted Shadows/Gradients**: Keep surfaces flat (`#f0f1fa` / `#e4e6ef` / `#1a2ffb`); depth comes from scale, negative space, and full-bleed 4:3 photography.

## 5. Blind-Test Prompt Skeleton

````markdown
Build a single-page editorial showcase website for [BRAND], a [DOMAIN] studio/company, using the `editorial-kinetic` design grammar:
- Palette: `#f0f1fa` cool off-white canvas, `#e4e6ef` secondary surface, `#000000` ink, `#1a2ffb` electric cobalt interactive accent, and `#2b2e3a` deep slate contrast band (or `#1a2ffb` full-bleed state-flip section where header text transitions to `#ffffff`).
- Typography: `'Space Grotesk'` (fallback for Aeonik) in weights `400`, `500`, and `400 italic` ONLY (strictly zero `700` bold), paired with `'IBM Plex Mono'` (`400`, `500`) for `0.9vw` uppercase metadata. Hero statement at `2.5vw` (`line-height: 1.1`), showcase titles at `3vw` inside `1em` `overflow: hidden` masks, section display statements at `8vw` (`letter-spacing: -0.02em`).
- Layout: 12-column CSS Grid (`gap: 2vw`, `padding: clamp(30px, 4vw, 50px) max(5vw, 40px)`), fixed minimalist header, asymmetric hero title at `grid-column: 4 / span 5` over a subtle ambient `<canvas>` backdrop, staggered 2-column showcase grid (`span 6`, `padding-top: 65%`, `border-radius: 15px`, alternating `margin-top: 5em–8em`), and pill CTAs (`border-radius: 6em`, `height: 3.3em`, `cubic-bezier(0.35, 0, 0, 1) 0.5s` hover flip to `#1a2ffb` + `#ffffff`).
- Responsive & A11y: Collapse to single column below `812px` (`gap: 4vw`), guard hover effects with `@media (hover: hover)`, and respect `prefers-reduced-motion: reduce`.
````
