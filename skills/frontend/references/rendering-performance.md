# Rendering Performance & Loading Experience

> **Load when**: optimizing initial load, Core Web Vitals (LCP / CLS / INP), image/media priority, CJK web fonts, main-thread long tasks, or bundle splitting / re-render hotspots.
> **Do NOT load when**: picking visual aesthetics (see `ux-design`), motion curves (`motion-physics.md`), or state/race architecture (`component-data-flow.md`).

Framework-agnostic contracts grounded in web.dev Core Web Vitals (LCP, CLS, INP, Long Tasks, Font Best Practices, `size-adjust`) and Dan Abramov (*Before You memo()*). Complements `motion-physics.md` and `component-data-flow.md` with zero overlap.

## 1. LCP & Above-the-Fold Resource Priority (`LCP <= 2.5s`)
- **Discoverable LCP media**: the primary above-the-fold hero image or media must be discoverable directly in initial HTML (`<img src>` or `<picture>`), never hidden behind JS-injected markup or late CSS `background-image`. Avoid stuffing huge inline blobs into HTML solely to game LCP if they induce `> 100ms` initial parse long tasks.
- **Priority discipline**: mark the single LCP image with `fetchpriority="high"` (`decoding="async"` is allowed) and **never** add `loading="lazy"` to above-the-fold images (`UI_LAZY_HIGH_PRIORITY_CONFLICT`). Apply `loading="lazy" decoding="async"` to below-the-fold `<img>` media and never overwrite `img.loading` to `'eager'` via runtime JS.
- **Selective preload**: reserve `<link rel="preload">` strictly for `<= 2` genuinely critical late-discovered assets (e.g., LCP image or primary heading font); never spam preload links that starve critical CSS/HTML.

## 2. CLS & Geometric Stability (`CLS <= 0.1`)
- **Container-level geometry reservation**: every `<img>`, `<video>`, `<iframe>`, chart stage, async card slot, and paginated/async result list (`component-data-flow.md` §3) must reserve explicit **container-level** dimensions before data arrives (`width`/`height`, `aspect-ratio`, skeleton row count matching initial page size with total skeleton height `>= 90%` of initial populated height, or fixed-height inner scrolling).
  - For progressively rendered charts, pre-allocate fixed grid/track slots rather than batch-appending flex items that shrink existing siblings.
- **No unreserved top insertion**: never inject banners, progress bars, or async headers into document flow above already-rendered viewport content without pre-reserved slot height (use a fixed slot or overlay/drawer instead).

## 3. INP, Main-Thread Yielding & Layout Thrashing (`INP <= 200ms`)
- **Zero long-task input blocking**: keep synchronous event-handler work under `50ms`; break heavy filtering, sorting, parsing, or batch DOM work into chunks that yield to the main thread (`scheduler.yield()` with `setTimeout(0)` fallback) or offload to a Web Worker.
- **Zero layout thrashing**: never interleave DOM geometry reads (`offsetHeight`, `getBoundingClientRect`, `scrollTop`) with DOM style/layout writes inside a loop; batch all reads before all writes (or defer writes to `requestAnimationFrame`).
- **Immediate input echo (`< 16ms`)**: text inputs must echo keystrokes synchronously within one frame (`< 16ms`) without debounce lag; debounce, yield, or defer only the expensive downstream filter/re-render work.

## 4. CJK Font Loading & On-Demand Code Splitting
- **System font stack or subsetted CJK**: never load an unsubsetted multi-megabyte CJK webfont synchronously; prefer the OS system CJK stack for body text. Custom Latin/numeric/display or subsetted CJK typography must use WOFF2 + `unicode-range` subsetting, `font-display: swap` (or `optional`), and fallback metric alignment (`size-adjust` / `ascent-override`).
- **Route & interaction-level lazy loading**: split heavy non-critical modules (rich-text editors, charting libraries, PDF/CSV exporters, diff viewers) via dynamic `import()` loaded on demand; never defer core above-the-fold handlers into async chunks.
  - **First-open mount/render of lazy modules must chunk/Worker-offload both heavy data aggregation and DOM/SVG work** so first click stays responsive (in self-contained single-file prototypes, execution-lazy `import(blobUrl)` is an acceptable substitute for multi-chunk transport-lazy `import()`).

## 5. Anti-Dogma Guardrails (Before You `memo`)
- **Structure before memoization**: when re-renders are slow, measure with a profiler first, then isolate changing state by moving state down or lifting static subtrees via `children`/slots before reaching for `React.memo`/`useMemo`/`useCallback`.
- **Zero idle compositor-layer spam**: keep permanent `will-change` at rest to **0** (apply `will-change: transform/opacity` dynamically on `<= 2` active elements only during an active transition, then remove).
- **No synthetic score-gaming**: never sacrifice real first-interaction responsiveness or bloat initial HTML with huge inline payloads just to game an initial-load metric.

## 6. 100-Point Performance Audit Rubric (Static + Playwright / CDP)
**Measurement protocol**: `1440×900` viewport, **1× CPU is the pass/fail scoring baseline** (4× CPU is a non-scoring diagnostic stress check reported separately); CLS is measured across initial load, scrolling to async regions before settlement, top-level status/progress updates, and overlay/modal async chart settlement.
**Scoring formula**: equal weight across applicable sub-assertions within each dimension (`0/1` binary); if an element class is absent (e.g., no below-the-fold `<img>` or no `@font-face`), mark that sub-assertion `N/A` and redistribute its dimension weight across remaining applicable assertions (no vacuous-truth free points); `>= 90` PASS:

| Dimension | Weight | Binary Sub-Assertions (Bound Directly to §1–§5) |
|---|---:|---|
| **LCP & Priority (§1)** | 25 | (1a) LCP hero image is in initial HTML with `fetchpriority="high"` and zero `loading="lazy"` (`UI_LAZY_HIGH_PRIORITY_CONFLICT` clean); (1b) Below-the-fold `<img>` elements retain runtime `img.loading === 'lazy'` + `decoding="async"` without JS eager-promotion (`N/A` if none); (1c) Observed `LCP <= 2500ms` via `PerformanceObserver` and LCP element matches the marked above-the-fold hero |
| **CLS & Geometry (§2)** | 25 | (2a) All media, async cards, and paginated/async list containers reserve container-level geometry (`>= 90%` height match or fixed scroll) with zero unreserved top-flow insertion; (2b) Full load + in-viewport async/progress/overlay settlement measures `CLS <= 0.1` |
| **INP & Main Thread (§3, §4)** | 25 | (3a) Heavy filter/batch/lazy-mount actions yield or stay `< 50ms` per task (zero blocking long tasks during typing/click); (3b) Zero read-write DOM layout thrashing loops in source; (3c) Interactive typing/click `INP <= 200ms` with synchronous `< 16ms` input echo |
| **CJK Fonts & Lazy Modules (§4)** | 15 | (4a) Zero unsubsetted CJK blocking webfonts; any custom `@font-face` sets `font-display` + fallback stack (`N/A` only if CSP-forced, else verified); (4b) Heavy non-above-the-fold modules load lazily on first click without blocking first paint |
| **Restraint & Isolation (§1, §5)** | 10 | (5a) Zero idle `will-change` at rest and selective `<link rel="preload">` (`<= 2`); (5b) Local typing/interaction causes zero unnecessary DOM mutations on unrelated subtrees (Hero, gallery, static metrics verified via `MutationObserver`) |
