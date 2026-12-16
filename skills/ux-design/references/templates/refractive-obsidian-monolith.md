# Refractive Obsidian Monolith

## 1. Header Metadata

- **Template ID**: `refractive-obsidian-monolith`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Pure black (`#000000`) with specular obsidian-glass surfaces (`rgba(255, 255, 255, 0.04)`) and editorial serif contrast
- **Motion Tier**: `canvas-ambient`
- **Best Fit**: Developer APIs, cryptographic/security infrastructure, cloud primitives, precision SDK launches
- **Do Not Use For**: High-key playful consumer apps, dense multi-column news portals, neon cyberpunk themes
- **Verified**: 2026-12-15 · Blind test on `Kestrel KMS` (zero-knowledge enclave orchestration)

## 2. Visual Invariants & Tokens

```css
:root {
  --bg-black: #000000;
  --bg-elevated: #0b0b0c;
  --glass-fill: rgba(255, 255, 255, 0.04);
  --glass-border: rgba(255, 255, 255, 0.12);
  --ink-primary: #ffffff;
  --ink-muted: rgba(255, 255, 255, 0.56);
  --emerald: #00d294;
  --cyan: #00b7d7;
  --blue: #3080ff;
  --amber: #f99c00;
  --font-serif: 'Instrument Serif', Georgia, serif;
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, monospace;
}
```

- **Editorial Serif + Precision Mono Contrast**: Hero & section headings (`clamp(52px, 6.4vw, 84px)`, `line-height: 0.96`) use an editorial serif (`Instrument Serif` / `Domaine` style) with a muted `rgba(255,255,255,0.54)` italic keyword, paired against `Inter` body copy and `JetBrains Mono` SDK blocks.
- **Specular Obsidian Shading**: 3D monolith faces and UI cards rely strictly on directional rim light (`rgba(255,255,255,0.22–0.60)` strokes) and deep `#16161a -> #4e5056` grayscale specular ramps so sub-cubes stay legible on `#000000` — never colorful neon gradients.

## 3. Layout & Component Grammar

- **72px Pure-Black Header**: Isometric beveled cube brand mark, muted nav links, and crisp `#ffffff` pill CTA.
- **Asymmetric Hero Split (`1.05fr : 0.95fr`)**:
  - Left column: Monospace status pill (`#00d294` emerald dot), editorial serif `h1`, 2-line technical summary, and dual `#ffffff` / `1px` ghost pill CTAs (`Explode Shards` toggles 3D monolith spacing).
  - Right column: `440px` interactive 3D segmented obsidian monolith (`2x2x2` sub-cube array with painter-sorted specular faces and pointer drag rotation).
- **Centered SDK Integration Band**: Editorial serif section header above a single `#08080a` `16px`-radius terminal card (`inset 0 1px 0 rgba(255,255,255,0.1)`) with APG-compliant language tabs (`TypeScript` / `Rust` / `Go`, `>=52px` wide, `aria-controls`, roving `tabindex`, `ArrowLeft`/`ArrowRight`/`Home`/`End`) and a keyboard-focusable `<pre>` (`tabindex="0"`, `role="tabpanel"`, `aria-label`).

## 4. Motion & Interaction

- **Interactive 3D Segmented Cube**: Continuous slow auto-orbit (`0.004 rad/frame`) interrupted smoothly by pointer drag (`lerp: 0.08`) and `ArrowLeft`/`ArrowRight`/`R` keys, plus `Explode Shards` (`0.06 -> 0.36` gap) and `Reset View` resetting both rotation and exploded shard state.
- **90° Pulse Rotation**: Header CTA triggers a crisp `90°` (`Math.PI * 0.5`) target rotation on the monolith.
- **`prefers-reduced-motion` Fallback**: Stops continuous idle rotation while preserving manual drag inspection and shard explosion toggling.

## 5. Anti-Patterns (Hard Bans)

- **Never color the 3D monolith with rainbow/neon gradients** — keep it strictly dark obsidian (`#0e0e12`–`#38393c`) with crisp white specular edge highlights.
- **Never replace the editorial serif headline with a generic bold geometric sans** — the serif-to-terminal contrast is the template's signature tension.
- **Never overcrowd the page with feature grids above the SDK terminal** — let the 3D monolith and code integration breathe.
- **Never make ungrounded absolute cryptographic/latency claims** — state illustrative BFT/quorum assumptions (`f = 2`, `6-of-8`) and link public protocol specs (e.g., BLAKE3, RFC 8032).

## 6. Blind-Test Prompt Skeleton

````
Build a pure-black (`#000000`) developer infrastructure flagship page for [BRAND], a [DOMAIN] platform:
- Typography & Accents: Pair editorial serif headlines (`Instrument Serif`, `clamp(52px, 6.4vw, 84px)` with one muted `rgba(255,255,255,0.54)` italic keyword) against `Inter` copy and `JetBrains Mono` SDK blocks accented by `#00d294` emerald, `#00b7d7` cyan, and `#3080ff` blue.
- Hero & 3D Monolith: Structure a `1.05fr : 0.95fr` split with left-aligned copy + dual pill CTAs and a right-hand `440px` interactive 3D `2x2x2` segmented obsidian monolith cube (painter-sorted faces with grayscale specular shading, pointer drag rotation, `90°` pulse button, and an `Explode Shards` toggle).
- SDK Card & Reduced Motion: Below the hero, center an editorial serif section header above a `#08080a` `16px`-radius SDK terminal card (`TypeScript` / `Rust` / `Go` tabs) with `prefers-reduced-motion` support that pauses idle cube rotation while preserving drag and shard controls.
````
