# Color, Contrast & CJK/Latin Typography

> **Load when**: defining design tokens, dark/light themes, contrast budgets, density tiers, breakpoints, or bilingual CJK + Latin typography.
> **Do NOT load when**: reviewing async logic or browser gesture physics.

## 1. Perceptual Color Discipline (OKLCH / LCH)
- **Minimal token root**: define surface hierarchy from a small perceptual base (`base surface`, `accent`, `contrast step`) rather than 80+ hand-picked hex variables that drift between light and dark themes.
- **Quiet chrome vs. data encoding**: keep 90% of UI chrome neutral, reserving chrome accent strictly for the primary CTA, focus rings, and active/error anomalies. Data-encoding colors (chart series, mineral timeline spans, category dots distinct from priority hues) are exempt from chrome suppression when every hue carries semantic meaning.
- **WCAG AA hard floor**:
  - Normal body text (`< 24px` regular or `< 18.66px` bold): `>= 4.5:1` contrast against its rendered background.
  - Large text, icons, and interactive borders (including hover/active outlines on both light and dark surfaces): `>= 3.0:1` contrast.
  - High-contrast mode and dark mode must preserve these floors without pure `#000000` + `#ffffff` harsh halation (prefer neutral obsidian canvas + off-white text).

## 2. Typography & CJK First-Class Rules
- **Weight cap**: avoid `font-extrabold` (`800`) and `font-black` (`900`) on UI headings and especially on CJK glyphs where dense strokes bleed together; stick to `400` (body), `500` (UI labels/buttons), `600` (section headings), and `700` max (hero display).
- **CJK line-height & measure**:
  - Chinese/Japanese UI and card copy uses `1.6–1.75` leading; long-form `Read` prose may open to `1.75–1.85` (English stays `1.45–1.55`) because square CJK glyphs lack ascenders/descenders.
  - Keep reading measure comfortable (`34–42` full-width CJK characters or `60–72ch` Latin per line); never set Chinese prose or helper notes in monospace.
- **Font pairing & system fallback**: always declare CJK-aware system fallbacks after Latin display fonts (`"Inter", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif`) so Windows/macOS never fall back to SimSun.
- **Numeric alignment**: dynamic counters, KPI metrics, prices, timestamps, and table columns require tabular numeral alignment (CSS mechanics owned by `frontend`).

## 3. Minimal Shared Token, Density & Breakpoint Contract
Shared optical tokens referenced by `surface-modes.md` baselines (4px grid applies to layout spacing only, not these optical steps):

| Token Group | Canonical Values / Tiers | Scope & Invariant |
|---|---|---|
| **Surface** | `canvas-white` (`#ffffff`), `canvas-cool` (`#f6f7f9`), `canvas-paper` (`#faf9f5`, `Read` long-form only), `obsidian-base` (`#0b0c0e` / `#111215`), `obsidian-elevated` (`#17181c`) | Neutral low-chroma bases; never use Tailwind blue-slate for dark consoles or warm paper for pricing/changelogs |
| **Ink & Hairline** | Muted ink `>=4.5:1` (`#595962` on light, `#a1a1aa` on obsidian); decorative hairline `1px`; interactive hover border `>=3.0:1` (`rgba(0,0,0,0.42)` light, `rgba(255,255,255,0.34)` dark) | Never let dark-on-dark hover borders disappear |
| **Control Density** | `compact` (`32px`, dense Operate toolbars/settings/filters) · `default` (`38px`, standalone auth/entry forms) · `touch` (`44px`, mobile/touch targets) | `44px` hard floor on mobile rows/nav/actions; non-primary inline mobile controls `36–43px` MUST carry `data-compact-target` + `>=8px` gap (`ui_runtime_probe.py` checks `>=36px` only when flagged) |
| **Viewport / Breakpoint** | `mobile` (`375–390px`) · `half-screen` (`820px`, collapse `768–860px`) · `compact-desktop` (`1024px`) · `desktop` (`1440px`) | Single contract shared by baselines, L3b `ui_runtime_probe.py`, and L3c `review-checklist.md` |
| **Operate Sharpness** | Title `16–18px` (`<=1.3x` body) · panel radius `6–8px` · unbranded primary CTA neutral graphite (`#111113` light / `#f4f4f5` dark) | Prevent generic AI-admin look (`28px` H1 + `12px` puffy cards + arbitrary forest-green/indigo accents) |
