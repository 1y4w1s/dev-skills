# Template Card: `indigo-editorial-studio`

- **Tier**: `3` (`Persuade` / `Experience`)
- **Polarity**: Dual-polarity (`#000000` obsidian hero + `#edf1f5` cool-grey archive + `#100037` deep indigo band) with `#584dff` electric violet accent
- **Motion Tier**: `canvas-ambient` (boundary-faded radial aura field, `0.25s–0.35s` editorial lift transitions, and interactive batch/state readout)
- **Best Fit**: Research labs, boutique engineering/product studios, fragrance/material R&D, and editorial case-study flagships
- **Do Not Use For**: Dense CRUD admin consoles, terminal-only dev tools, or flat monochrome wireframes
- **Verified**: `2026-12-15` · Live CSS extraction (`:root` `--purple`, `--cool-grey`, `--dark-purple`, `--vertical-gutter`, `--border-radius-lg`) + round-trip blind test on botanical molecular distillation lab (`verdant_distill.html`)

## 1. Visual Invariants & Tokens

```css
:root {
  --gutter: 1.6rem;
  --vertical-gutter: 8rem;
  --border-radius: 0.8rem;
  --border-radius-lg: 1.6rem;
  --white: #ffffff;
  --black: #000000;
  --purple: #584dff;
  --cool-grey: #edf1f5;
  --dark-purple: #100037;
  --mid-grey: #c7c7c7;
  --bg: #000000;
  --bg-subtle: #171717;
  --bg-subtle-invert: #edf1f5;
  --bg-invert: #ffffff;
  --text-bold: #ffffff;
  --text-regular: #cac5ca;
  --text-subtle: #79767a;
  --text-bold-invert: #000000;
  --text-regular-invert: #313033;
  --text-subtle-invert: #605d62;
  --border-subtle: #313033;
  --border-subtle-invert: #c7c7c7;
  --ease-editorial: cubic-bezier(0.22, 1, 0.36, 1);
}
```

- **Typography**: `Inter` / `Basis Grotesque` (`400`, `500`) paired with italic serif accents (`Cormorant Garamond` / `PP Eiko`, `400 italic`) inside hero/section headlines and `JetBrains Mono` (`1.2rem`, uppercase `0.08em` tracking) for metadata and tags.
- **Radius & Rhythm**: `1.6rem` (`16px`) outer card radius on `#edf1f5` cool-grey bands, `999px` pill CTAs and tags, and generous `--vertical-gutter` section breathing room.

## 2. Layout & Component Grammar

1. **Frosted Obsidian Top Bar**: Fixed translucent bar (`rgba(0, 0, 0, 0.72)` + `blur(12px)`) with a `0.8rem` `#584dff` brand dot left, clean text links, and a `#584dff` pill CTA right.
2. **Dark Editorial Hero**: Full-height `#000000` stage with a mixed sans + italic-serif display headline (`clamp(4.4rem, 7.2vw, 10.4rem)`), bottom hairline summary bar, and a boundary-faded `#584dff`/`#100037` radial aura canvas behind it.
3. **Cool-Grey Case Archive (`#edf1f5`)**: Full-bleed polarity flip to `#edf1f5` featuring a full-span `#100037` featured monograph card followed by a `2`-column `#ffffff` card grid with `1px solid #c7c7c7` borders and `999px` pill tags; include the featured card in category filtering so filter counts (`All (N)`, discipline counts) match visible cards exactly.
4. **Deep Indigo Spectrum Band (`#100037`)**: Asymmetric `1.1fr / 0.9fr` split pairing an italic-serif thesis statement with an interactive hairline-ruled specification list.

## 3. Motion & Interaction

- **Boundary-Faded Radial Aura**: Compute each radial orb's max radius relative to container edges via `ResizeObserver` and fade outer stops smoothly to `rgba(0,0,0,0)` so glows never clip against viewport edges.
- **Editorial Lift & Modal Focus**: Case cards lift `translateY(-4px)` over `0.35s cubic-bezier(0.22, 1, 0.36, 1)` with `#584dff` border highlight; dossier modals stay `inert` + `visibility: hidden` when closed, open with `visibility 0s linear 0s` + background landmark `inert`, and trap focus in both normal and reduced motion.
- **Reduced Motion**: Collapse transition durations and pause orb drift under `prefers-reduced-motion: reduce`.

## 4. Anti-Patterns (Hard Bans)

- Never mix `#584dff` electric violet with warm neon oranges or greens; keep the chromatic accent strictly within `#584dff` / `#100037` / `#dcd9ff`.
- Never place dense 4-column SaaS feature grids inside the `#edf1f5` case band; preserve the featured full-span + 2-column monograph rhythm.

## 5. Blind-Test Prompt Skeleton

````
Build a single-page editorial flagship for [BRAND] in the [DOMAIN] domain using the `indigo-editorial-studio` aesthetic:
- Palette & Type: #000000 obsidian hero transitioning into an #edf1f5 cool-grey monograph archive and a #100037 deep indigo closing band, accented by #584dff electric violet; pair Inter (400, 500) body and display sans with Cormorant Garamond italic serif focal words and JetBrains Mono uppercase metadata.
- Hero & Navigation: Include a fixed frosted obsidian navbar with a #584dff pill action button and a full-viewport hero backed by a ResizeObserver-anchored radial aura canvas whose glow radii attenuate smoothly before touching container edges.
- Archive & Closing Bands: Add a 2-column #edf1f5 case-study band led by a full-span #100037 featured card with 1.6rem border radius and 999px pill tags, plus a 1.1fr/0.9fr deep indigo split section with an interactive hairline specification list; honor prefers-reduced-motion: reduce and avoid dense multi-column grids or competing warm accents.
````
