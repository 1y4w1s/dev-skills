# Template Card: `monochrome-typographic`

- **Template ID**: `monochrome-typographic`
- **Tier**: `Tier 3` (`Persuade` / `Experience`)
- **Polarity**: Monochrome atmospheric (`#000000` / `#4e4e4e` radial luminance) with `#ffffff` ink, `#d7d7d7` hairlines, and thin-film oil-slick iridescence along fluid edges
- **Motion Tier**: `canvas-ambient` (WebGL2 Ping-Pong FBO ferrofluid mouse trail + 6-slot cursor glitch cluster + scroll scramble + vertical split-text row hover + `atan2` tracking arrow)
- **Best Fit**: Creative developers, cinematographers, analog/archival labs, boutique studios, editorial monographs
- **Do Not Use For**: Multi-metric SaaS dashboards, colorful consumer e-commerce, dense image-card grids, form-heavy workflows
- **Verified**: `2026-12-15` · Live CSS/DOM + GLSL disassembly + round-trip blind test on Kyoto photochemical film lab (`kurogane_film.html`)

## 1. Visual Invariants & Tokens

### Color Palette & Surface Luminance
```css
:root {
  --color-black: #000000;
  --color-white: #ffffff;
  --color-border: #d7d7d7;
  --color-muted: #c2c2c2;
  --color-surface-mid: #4e4e4e;
}
```
- **Zero Static Chromatic Accent**: Base UI and typography are pure monochrome (`#000000` -> `#4e4e4e` -> `#d7d7d7` -> `#ffffff`) with `1px` hairline borders and frosted glass (`backdrop-filter: blur(24px)` on `rgba(103, 103, 103, 0.14)`).
- **Shader-Only Thin-Film Iridescence**: Color appears strictly along the outer boundary (`gray ∈ (0, 0.15)`) of the WebGL2 fluid trail via IQ cosine phase (`0.5 + 0.5 * cos(vec3(1.0, 2.0, 3.0) + rainbowPhase)`), expanding inward when `iHold` is active.

### Typography & Fluid `svw` Scale
- **Display Serif**: `'PP Editorial Old'` (fallback `'Cormorant Garamond'`, weight `300` / `200` ultralight — **zero `700` bold**).
- **Mono Metadata**: `'Sometype Mono'` (`400`, `600`, `700`, fallback `'JetBrains Mono'`) for scroll meter, corner coordinates, ASCII micro-tags (`‹reel/›`), and tabular row metadata.
- **Script / Swash Accent**: `'PP Playground'` (fallback `'Instrument Serif'` italic) embedded inline on single leading characters or short emphasis words inside display headlines.
- **3-Tier `svw` Scale** (mobile -> tablet `@media (min-aspect-ratio: 3/5) and (min-width: 768px)` -> desktop `min-width: 1200px`):
  - `--text-xxl`: `14.92svw` -> `11svw` -> `7.52svw` (`line-height: 0.85`, `letter-spacing: 0.02em–0.03em`)
  - `--text-xl`: `13svw–20.94svw` -> `8.2svw` -> `4.86svw` (`line-height: 0.85–0.92`)
  - `--text-l`: `7.46svw` -> `3.9svw` -> `2.31svw` (`line-height: 1.1–1.2`)
  - `--text-m`: `6.23svw` -> `max(15px, 1.95svw)` -> `max(20px, 1.56svw)` (`line-height: 1`)
  - `--text-xs`: `3.48svw` -> `max(13px, 1.36svw)` -> `max(14px, 0.81svw)`
  - `--text-xxs`: `2.98svw` -> `max(12px, 1.17svw)` -> `max(12px, 0.69svw)`

### Grid & Breakpoints
- **Viewport Margin & Gutter**: `--grid-margin: 24px`, `--grid-gutter: 10px` (tablet/desktop `24px`).
- **Aspect-Aware Breakpoints**: `@media (min-aspect-ratio: 3/5) and (min-width: 768px)` and `min-width: 1200px`; pointer interactions gated with `@media (hover: hover)`.

## 2. Layout & Component Grammar

- **Fixed Top Header**: Left = `1px` bordered horizontal scroll-progress bar + live `0%–100%` mono readout; Right = uppercase mono links + 3D perspective-flip `Contact` CTA (`perspective: 200px`, `rotateX(90deg)` flip to solid `#ffffff` / `#000000`).
- **Full-Viewport Typographic Hero (`100svh`)**: Staggered 3-line display headline (`left` / `right` / `center`) with an inline italic swash character, anchored by 3-column `Sometype Mono` metadata strips at top and bottom edges.
- **Poetic Split-Line Narrative**: Centered `text-xl` manifesto with inline bordered mono callout (`since YYYY`) followed by an asymmetric `flex-row` split (`44ch` mono body left, `text-l` serif statement right).
- **Tabular Work List (Zero Image Cards)**: Hairline-divided horizontal rows (`Title | ./YYYY | Meta 1 | Meta 2 | Action`) with an `atan2` cursor-tracking arrow widget in the section header; hovering a row slides two stacked serif title copies vertically inside a `1.05em` `overflow: hidden` mask.
- **Full-Viewport Footer (`min-h-svh`)**: Top ASCII/mono markers, centered `text-xxl` farewell display with inline swash letter, and 1px-bordered bottom bar.

## 3. Motion & Interaction (WebGL2 + DOM)

- **WebGL2 Ping-Pong FBO Fluid Trail**:
  - **Pass 1 (Buffer A)**: Uses a **single-channel coherent grayscale smooth noise texture** (`R = G = B` so curl direction, radius jitter, and opacity stay coupled). Paints a segment-capsule brush `[iMousePrev, iMouse]` **only while moving** (`iMouse.z` drops to `0` after ~90ms idle), advects via height-field normal + 3-octave `fbm` (`scale = 0.075`, `speed = 0.01`, `strength = 1.85`), and decays linearly (`max(paint, frame.r - iTimeDelta * 0.95)`).
  - **Pass 2 (Display)**: Computes 3D normal with `pow(gray, 3.0)` for `normal.z`, renders `vec3(0.3) * (1.0 - abs(normal.z))` backlight, `pow(ndotl * 0.5 + 0.5, 20.0)` specular highlight, IQ cosine rainbow fringe on `smoothstep(mix(0.15, 1.0, iHold), 0.0, gray)`, dither, and radial `#4e4e4e` background mix.
- **6-Slot Cursor Glitch Cluster & Scroll Scramble (Optional)**: Keep the primary interaction focused on the WebGL2 thin-film trail and vertical split-text work rows; only add the `9em` trailing monospace cluster (`lerp 0.16`) or ASCII scramble when the project specifically calls for raw archival telemetry.
- **Reduced Motion**: Under `@media (prefers-reduced-motion: reduce)`, skip WebGL loop, hide cursor cluster, and disable transitions.

## 4. Anti-Patterns (Hard Bans)

- **No Static Chromatic Accents**: Never add solid brand colors to UI controls; keep color strictly inside the shader's thin-film edge.
- **No Uncorrelated RGB Noise in Buffer A**: Always use coherent grayscale noise (`R = G = B`) so the trail forms silky wisps instead of static splatter.
- **No Stationary Fluid Puddle**: Reset `iMouse.z` to `0` when pointer stops so the trail fades cleanly.
- **No Bold Serif Display**: Keep display headlines `300` / `200` ultralight.
- **No Duplicate Accessible Names or Truncated Narrow Rows**: Mark duplicated vertical `split-mask` hover spans and `<br>` with `aria-hidden="true"`, unwrap `.split-mask` cleanly on narrow (`<=760px`) viewports so full row titles stay visible, use `font-variant-numeric: tabular-nums` on numeric readouts, and replace pointer-trail prompts with static copy under `prefers-reduced-motion: reduce` or coarse pointers.

## 5. Blind-Test Prompt Skeleton

````markdown
Build a single-page monochrome typographic showcase website for [BRAND], a [DOMAIN] studio/practice, using the `monochrome-typographic` design grammar:
- Palette: Pure monochrome luminance (`#000000`, `#4e4e4e` radial backdrop, `#ffffff` ink, `#d7d7d7` 1px borders, zero static chromatic accents) over a full-screen WebGL2 Ping-Pong FBO fluid trail.
- Buffer A Fluid Trail: Use coherent grayscale smooth noise (`R=G=B`), paint `[iMousePrev, iMouse]` capsule only while moving (`iMouse.z = 0` on idle), advect with `scale = 0.075` 3-octave `fbm` + height-field normal, and decay (`frame.r - iTimeDelta * 0.95`).
- Fluid Display Pass: Compute `normalize(vec3(right - left, down - up, pow(gray, 3.0)))`, adding `0.3 * (1.0 - abs(normal.z))` backlight, `pow(ndotl * 0.5 + 0.5, 20.0)` specular, and IQ cosine thin-film rainbow edge (`0.5 + 0.5 * cos(vec3(1,2,3) + ndotl * 4.0 - uv.y * 3.0 - 3.0 + iTime * 2.0) * smoothstep(mix(0.15, 1.0, iHold), 0.0, gray)`).
- Typography: `'Cormorant Garamond'` (`300` light, zero `700` bold) at fluid `svw` scale (`7.52svw` desktop / `14.92svw` mobile, `line-height: 0.85`), `'Instrument Serif'` italic for single-letter inline swash accents, and `'Sometype Mono'` (`400`, `600`, `700`) for `0.69svw–0.81svw` metadata.
- Layout: Fixed header (`24px` inset) with `0%–100%` scroll bar left and 3D `perspective(200px) rotateX(90deg)` frosted CTA right; `100svh` 3-line staggered hero; centered `text-xl` manifesto; asymmetric split narrative; and `100svh` footer.
- Micro-Interactions: Hairline tabular `Selected work` rows with `atan2` cursor-tracking arrow and vertical split-text (`translateY(-50%)` in `1.05em` mask) on hover; 6-slot `lerp` monospace cursor glitch cluster; and scroll-triggered `.glitch-text` scramble.
- Responsive & A11y: Use aspect-aware breakpoints (`(min-aspect-ratio: 3/5) and (min-width: 768px)` and `1200px`), gate hover with `@media (hover: hover)`, and respect `prefers-reduced-motion: reduce`.
````
