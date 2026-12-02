---
name: frontend
description: Frontend and desktop UI engineering execution. Owns interaction state completeness, URL-as-state, AbortController race protection, frequency-tiered motion physics, tabular-nums stability, CJK/dirty-data layout resilience, and deterministic UI gates. Does NOT own visual direction, Surface Mode choice, or branding (see skills/ux-design/SKILL.md).
---

# Frontend Engineering Skill

## Scope Boundary (Zero Overlap with `ux-design`)
- **Owns**: 6-state flows, URL-as-state, race cancellation, motion physics, `tabular-nums`, CJK/dirty-data safety, gate + probe execution, and L3c review tables.
- **Does NOT own**: Surface Mode, visual direction, brand palette, or assets (`skills/ux-design/SKILL.md`).
- **Precedence**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish` (`skills/ux-design/SKILL.md`).

## Mandatory Engineering Invariants
1. **Six-State Completeness**: every async view handles `idle`, `loading`, `empty`, `partial`, `error` (with recovery action), and `success`.
2. **Async Race & URL Safety**: cancel stale fetches with `AbortController` (or monotonic request ID); keep filters, pagination, tabs, and modal routes in URL search params so refresh/back works.
3. **Motion Physics**: animate only compositor properties (`transform`, `opacity`, plus short `<= 150ms` `filter: blur(2px)` crossfades per `motion-physics.md`); never use `transition: all`, `scale(0)`, or `ease-in` on enter; obey `prefers-reduced-motion`; gate hover effects behind `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: apply `tabular-nums` to counters, timers, prices, and numeric tables (mark dynamic counters with `data-numeric`/`data-counter`/`.kpi-value`/`td.num` for `ui_runtime_probe.py`); guard `nowrap` with `ellipsis` or scroll (for JS-rendered tables, scope CSS as `.table-scroll <child>` so `ui_gate.py` detects the scroll ancestor); set `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text.
5. **Deterministic Verification Before Claiming Done**:
   - Run `python scripts/ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine` (exit `0`, `status=PASS`; `--doctrine` scans `html/css/scss/vue` plus `.tsx`/`.jsx` class-token checks; a clean `ui_gate.py` run is syntax-only, **not visual approval**, and L3c review is required).
   - **MANDATORY Runtime Gate (HTML)**: run `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime` (`1440/820/375/320px`, reduced-motion, `>=44x44px` mobile hit targets); fix all failures before claiming done (disclose `SKIPPED_MISSING_RUNTIME` exit `3` in L3c).
   - Present UI reviews with both `Before/After` and `Anti-Slop & Probe` tables (`references/review-checklist.md`) citing exact file:line, probe metrics, and any waived `--doctrine` items.

## Lazy-Loaded References (Load ONLY When Needed)
- `references/motion-physics.md` — load when implementing transitions, drawers, popovers, tooltips, drag gestures, or reduced-motion.
- `references/state-and-resilience.md` — load when implementing async data views, forms, or CJK/dirty-data stress tests.
- `references/interaction-flow.md` — load when implementing modals/drawers, keyboard nav, focus restoration, Back history, form validation, or `aria-live`.
- `references/component-data-flow.md` — load when designing component boundaries, state ownership, API/storage schema parsing, race guards, or virtualization.
- `references/rendering-performance.md` — load when optimizing LCP/CLS/INP, image priority, CJK fonts, layout thrashing, task yielding, or lazy code splitting.
- `references/testing-and-gates.md` — load when writing Playwright E2E tests, boundary mocks, or negative-control canary gates.
- `references/security-boundaries.md` — load when handling HTML/Markdown sanitization, external links/redirects, auth cookies/CSRF/CSP, or `postMessage`.
- `references/i18n-and-compat.md` — load when implementing `Intl`, RTL/bidi, German expansion, 200% zoom/320px reflow, or Safari/Firefox compat.
- `references/review-checklist.md` — load when acting as L3c reviewer (`Before/After` + `Anti-Slop & Probe` tables).
- `../ux-design/references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — cross-reference `SM-01`–`SM-15` verified archetype invariants when implementing or reviewing a matching page.
- `../ux-design/references/color-and-type.md` — cross-reference §3 shared tokens, control density tiers (`32/38/44px`), and unified breakpoint contract.
