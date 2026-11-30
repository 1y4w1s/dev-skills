# Internationalization (i18n), RTL & Cross-Engine Compatibility

> **Load when**: building multi-locale UIs, RTL layouts (`dir="rtl"`), formatted dates/numbers/plurals, mobile/iOS form layouts, or auditing WCAG 2.2 zoom/reflow and Safari/Firefox quirks.
> **Do NOT load when**: writing pure backend scripts or single-language visual styling only (`ux-design`).

Framework-agnostic contracts grounded in W3C i18n (*Text Size in Translation*, *Inline Bidi Markup*), Ahmad Shadeed (*RTL Styling 101*), MDN (*Intl*, *CSS Logical Properties*), and WCAG 2.2 (`1.4.4`, `1.4.10`). Complements `state-and-resilience.md` with zero overlap.

## 1. Native `Intl`, Locale Sorting & Grapheme Safety
- **Use native `Intl` everywhere**: format numbers, currencies, percentages, dates (with explicit `timeZone` when displaying fixed UTC/billing timestamps), and plurals via `Intl.NumberFormat`, `Intl.DateTimeFormat`, and `Intl.PluralRules`—never hand-concatenate `"$" + n.toFixed(2)` or `count + " items"`.
- **Locale-aware sort & grapheme slicing everywhere**: sort human-readable strings with `Intl.Collator(locale)` (never raw `.sort()` / `<`); truncate or cap user-perceived characters via `Intl.Segmenter(locale, { granularity: 'grapheme' })` across **both UI previews AND storage/persistence/form limits**—never call raw `.slice()` on user text that may split emoji/ZWJ clusters into lone surrogates (`U+FFFD`).
- **Complete message templates & `<html lang>`**: never concatenate translated sentence fragments; use complete parameterized templates and update `document.documentElement.lang` on locale switch (governing screen-reader pronunciation and CJK glyph selection).

## 2. Text Expansion (+30%–100%) & Bidi / RTL Correctness
- **Translation expansion resilience**: never lock buttons, tabs, nav items, or form labels to narrow fixed pixel widths or fixed pixel `height`; use `min-height` and flexible wrapping so German/French compound words (`+30%–100%`) never clip or overlap. (A horizontally scrollable tab bar is acceptable when individual tab labels are unclipped, keyboard-reachable, and main-document overflow remains `0px`.)
- **CSS logical properties**: prefer `margin-inline`, `padding-inline`, `border-inline-start`, `inset-inline-end`, and `text-align: start` over physical `left`/`right` so `dir="rtl"` mirrors cleanly; never mix asymmetric 4-value physical `padding: top right bottom left` with logical `inset-inline-end` (use `padding-inline: start end`).
- **Bidi isolation & container-level LTR**: wrap mixed-script user strings in `<bdi>` and set `dir="auto"` on free-text inputs; mirror directional navigation arrows and sidebars, but **never mirror** code blocks, URLs, phone numbers, clocks, media scrubbers, or checkmarks (`✓`).
  - Set `dir="ltr"` on the **outer scrollable container itself** (e.g., `<pre dir="ltr">`, not only inner `<code>`) so RTL pages start at the beginning of code/URLs; let native `Intl` and bidi handle plain formatted numbers.

## 3. WCAG 2.2 Zoom (`200%`), Reflow (`320px`) & Cross-Engine Hygiene
- **200% text resize & 320px reflow**: base typography, buttons, tabs, and toolbars on relative units (`rem`/`em`, `min-height`, `flex-wrap`) so `200%` root font scaling (`html { font-size: 32px }`, WCAG `1.4.4`) and `320px` logical width (`1.4.10`) keep main-document overflow at `max(0, scrollWidth - clientWidth) === 0` (accounting for `scrollbar-gutter`).
  - Ensure zero overlapping or vertically clipped controls with full functionality (wide data tables and explicit horizontal tab strips may scroll internally), and never disable pinch-zoom (`user-scalable=no` / `maximum-scale<2`, `UI_ZOOM_DISABLED_VIEWPORT`).
- **Safari / WebKit & Firefox pitfalls**:
  - **Viewport units**: use `100svh` (optional `100vh` fallback for legacy browsers) for stable full-height hero containers; use `100dvh` + `env(safe-area-inset-bottom)` or `position: fixed; inset: 0` for dynamic full-screen drawers/sheets—never rely on bare `100vh` alone.
  - **iOS input auto-zoom**: keep desktop form inputs compact (`13–14px`), and set `font-size >= 16px` on text-entry controls (`input[type=text|search|email|tel|url|number|password]`, `<select>`, `<textarea>`) under mobile/coarse-pointer breakpoints (`@media (max-width: 768px)` / `(pointer: coarse)`).
  - **ISO dates, vertical Flex scroll & feature detection**: parse dates only as ISO 8601 (`2026-11-29T12:00:00Z`, never space-separated strings); add `min-height: 0` on **vertically scrolling** flex children (Firefox); pair `backdrop-filter` with `-webkit-backdrop-filter`; prefer `@supports` / JS feature detection over `navigator.userAgent` sniffing.

## 4. Anti-Dogma Guardrails
- **No heavy i18n framework tax on single-locale tools**: single-language apps need not install a full i18n library, yet must still honor ISO 8601 dates, `Intl` formatting, `200%` text resize, and cross-engine CSS hygiene.

## 5. 100-Point i18n & Cross-Engine Audit Rubric (Static + Playwright)
**Measurement protocol**: test `4 locales` (`zh-CN`, `en-US`, `de-DE`, `ar` RTL) across `4×4` normal viewports (`1440×900`, `820×900`, `375×812`, `320×568`) plus `4×3` at `200%` root font zoom (`html { font-size: 32px }` on `1440`/`820`/`375`); normalize document overflow as `max(0, scrollWidth - clientWidth)`. (Single-engine Chromium audits verify §3 Safari/Firefox items statically and note multi-engine verification as a separate pass.)
**Scoring formula**: equal weight across applicable sub-assertions within each dimension (`0/1` binary); `N/A` is permitted **only** when the app lacks that surface (with evidence) and redistributes weight within the dimension; `>= 90` PASS:

| Dimension | Weight | Binary Sub-Assertions (Bound Directly to §1–§4) |
|---|---:|---|
| **`Intl`, Collation & Templates (§1)** | 25 | (1a) Numbers, currency, dates, and plurals format via native `Intl.*` across `zh-CN`/`en-US`/`de-DE`/`ar` with synced `<html lang>`; (1b) Human-text sorting uses `Intl.Collator`, UI AND persistence truncation use `Intl.Segmenter` (zero split emoji/surrogates), zero space-date `new Date()` or fragmented sentence concat |
| **Expansion Resilience (§2)** | 20 | (2a) Under `de-DE` expanded labels (`+30%–40%+` & long compound words), `1440`/`820`/`375` main-document overflow is `0px`; (2b) Zero clipped or overlapping button/tab/label text under expansion (internally scrollable, unclipped, keyboard-reachable tab bars allowed) |
| **Logical CSS & RTL Bidi (§2)** | 20 | (3a) Switching to `ar` (`dir="rtl"`) mirrors layout/inline-start margins via logical CSS with `0px` overflow; (3b) Mixed-script user text uses `<bdi>`/`dir="auto"`, outer code/URL/phone scroll containers set `dir="ltr"` (starting at first char, not tail), and checkmarks/clocks stay unmirrored |
| **200% Zoom & 320px Reflow (§3)** | 20 | (4a) At `200%` root font size (`32px`) across `1440`/`820`/`375`, main-document overflow is `0px` and controls/toolbars use `min-height`/wrap with zero overlap or vertical clipping; (4b) At `320px` width, content reflows cleanly with `0px` main-document overflow and `UI_ZOOM_DISABLED_VIEWPORT` clean |
| **Cross-Engine Hygiene (§3)** | 15 | (5a) Zero bare `100vh` without `svh`/`dvh` or `fixed; inset: 0`, mobile text-entry inputs `>= 16px` under `<= 768px`/coarse pointer, vertically scrolling flex children have `min-height: 0`; (5b) Zero `navigator.userAgent` sniffing and zero unguarded non-standard APIs (`backdrop-filter` paired with `-webkit-` if used) |
