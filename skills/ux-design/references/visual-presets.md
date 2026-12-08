# Visual Presets & Layout Blueprints (Tier 2 & Tier 3)

> **Load when**: starting a **Tier 2** (`Operate`/`Read`) or **Tier 3** (`Persuade`/`Experience`) greenfield/redesign surface with no locked `DESIGN.md`.
> **Do NOT load when**: doing **Tier 0** localized edits or **Tier 1** brownfield work with an existing design system.

## 1. Anti-Template Hero Rules (Tier 3 Mandatory)
- **Never** generate the generic AI landing-page reflex: centered H1 + 1-line sub + 2 pill buttons + 3 equal-width rounded icon cards with purple-blue gradients.
- **Hero Density**: headline + 1 concise sentence + primary CTA (+ optional secondary link) all visible within `1280x800` without scrolling; keep hero copy `<= 80` words.
- **Single Accent Discipline**: 1 primary accent token for focal CTAs/highlights; surfaces rely on neutral tonal steps and `1px` hairline borders instead of heavy drop shadows.

## 2. Eight Curated Visual Presets (with Golden Exemplars)

| Preset | Tier & Surface Mode | `:root` OKLCH Tokens (bg / surface / ink / accent / border) | Typography & Rhythm | Hero / Shell Blueprint & Exemplar |
|---|---|---|---|---|
| **Editorial Ivory** | Tier 3 · `Persuade` / `Read` | `--bg: oklch(0.98 0.008 85); --surface: oklch(0.955 0.012 82); --ink: oklch(0.18 0.012 70); --accent: oklch(0.56 0.16 42); --border: oklch(0.87 0.014 80);` | Display serif (Newsreader, Noto Serif SC) + body sans (Inter, Noto Sans SC); tight display tracking `-0.03em` | **Editorial Split Hero** + bidirectional marginalia & proportional canon (`examples/tier3-editorial-ivory/index.html`) |
| **Swiss Technical Grid** | Tier 3 · `Persuade` / `Experience` | `--bg: oklch(0.975 0.004 100); --surface: oklch(0.945 0.005 100); --ink: oklch(0.14 0.005 100); --accent: oklch(0.58 0.21 28); --border: oklch(0.84 0.006 100);` | Geometric sans (Space Grotesk, Noto Sans SC) + mono metadata (JetBrains Mono); `0px`–`4px` crisp radius | **12-Col Hairline Grid**: exposed `1px` grid dividers, zero shadows, live hardware instrument (`examples/tier3-swiss-grid/index.html`) |
| **Linear Dark Precision** | Tier 3/2 · `Persuade` / `Operate` | `--bg: oklch(0.13 0.008 260); --surface: oklch(0.17 0.01 260); --ink: oklch(0.94 0.005 260); --accent: oklch(0.72 0.14 250); --border: oklch(0.28 0.012 260);` | Tight-tracked sans (Inter, Noto Sans SC) + `font-variant-numeric: tabular-nums` | **Product Stage Hero**: crisp headline + `Cmd+K` / arrow-key console stage (`examples/tier3-linear-dark/index.html`) |
| **Warm Paper Ops** | Tier 2 · `Operate` | `--bg: oklch(0.98 0.003 240); --surface: oklch(1 0 0); --ink: oklch(0.22 0.015 250); --accent: oklch(0.52 0.15 250); --border: oklch(0.89 0.008 240);` | High-legibility sans + `tabular-nums` on every KPI/table cell; `32/38/44px` density | **Inverted-L App Shell**: compact top bar + left rail, crisp `1px` card borders, `0ms` decorative motion |
| **Frontier Model Lab** | Tier 3 · `Persuade` / `Experience` | `--bg: oklch(0.078 0.006 252); --surface: oklch(0.112 0.008 252); --ink: oklch(0.97 0.003 252); --signal: oklch(0.76 0.145 205); --border: oklch(0.21 0.009 252);` | Metallic silver-white display gradient (`>= 3rem`, `-0.048em`) + `JetBrains Mono` `+` crosshairs | **100svh Cinematic Stage**: WebGL2 FBM aurora + film grain + streaming Capability Theater (`examples/tier3-frontier-model/index.html`) |
| **Kinetic Poster** | Tier 3 · `Experience` / `Persuade` | `--bg: oklch(0.962 0.011 82); --surface: oklch(0.932 0.014 80); --ink: oklch(0.145 0.010 55); --seal: oklch(0.52 0.215 26); --border: oklch(0.82 0.015 76);` | Oversized `Newsreader` display (`0.92` leading) + `JetBrains Mono` metadata; `Washi`/`Sumi` dual polarity | **Split-Polarity Poster**: `100svh` typographic poster + precision escapement dial + spatial composer (`examples/tier3-kinetic-poster/index.html`) |
| **Gallery Monochrome** | Tier 3 · `Experience` | `--bg: oklch(0.12 0.004 90); --surface: oklch(0.16 0.005 90); --ink: oklch(0.95 0.004 90); --accent: oklch(0.74 0.14 75); --border: oklch(0.26 0.006 90);` | Display sans/serif + `12px` mono captions; generous negative space | **Artifact-First Viewport**: primary visual/work occupies `>=65%` of initial viewport; navigation recedes to perimeter |
| **Calm Longform Read** | Tier 2 · `Read` | `--bg: oklch(0.985 0.005 90); --surface: oklch(0.96 0.006 90); --ink: oklch(0.20 0.01 80); --accent: oklch(0.46 0.16 255); --border: oklch(0.88 0.008 90);` | `65ch` measure, `1.7` body line-height, CJK `1.75` (Noto Sans SC / PingFang SC) | **Single-Column Measure**: sticky minimal outline + clean tables/code blocks, zero promo banners |

## 3. Zero-Prompt Auto-Scaffold (`DESIGN.md` Contract)
When the user provides a 1-sentence brief with no existing `DESIGN.md`:
1. Classify the request into **Tier 0–3**; only **Tier 2** and **Tier 3** pick a preset above.
2. Emit a concise `DESIGN.md` (or `:root` token block for single-file HTML) locking: Preset Name, Surface Mode, OKLCH `:root` tokens, font stack, radius/border rule, and Hero Blueprint.
3. For **Tier 3**, source real product captures or verified CC0/Wikimedia Commons photographs from `assets/photos.json` with attribution; never fabricate testimonials, metrics, or gradient-blob placeholders.
4. **Top-Designer Craft Details (Tier 3)**:
   - **Always load actual Webfonts** (`<link>` Google Fonts for `Newsreader` / `Plus Jakarta Sans` / `Inter` / `JetBrains Mono`) instead of declaring unimported font names that silently fall back to Arial/Segoe UI.
   - **Subtle Rim & Concentric Radius**: keep top specular highlights subtle (`0.12–0.18` alpha, never harsh `0.38–0.40` white bars stacked on solid borders); enforce concentric radius math (`innerRadius = max(4px, outerRadius - padding)`), and keep corner geometry consistent across buttons and frames.
   - **Authentic Data & SVG Craft**: charts/diagrams must carry real axis ticks, units, and asymmetric distributions—never 3 boxes connected by straight lines or symmetric placeholder bars; light editorial plates use `1px` hairline borders and real photography with an inline `onerror` SVG fallback so offline CI never breaks.
