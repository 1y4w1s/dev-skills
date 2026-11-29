---
name: frontend
description: Frontend and desktop UI engineering execution. Owns interaction state completeness, URL-as-state, AbortController race protection, frequency-tiered motion physics, tabular-nums stability, CJK/dirty-data layout resilience, and deterministic UI gates. Does NOT own visual direction, Surface Mode choice, or branding (see skills/ux-design/SKILL.md).
---

# Frontend Engineering Skill

## Scope Boundary (Zero Overlap with `ux-design`)
- **Owns**: 6-state UI flows, URL-as-state, async race cancellation, CSS/JS motion physics & interruptibility, `tabular-nums`, CJK/dirty-data overflow safety, deterministic gate + runtime probe execution, and `| Before | After | Why |` review output.
- **Does NOT own**: Surface Mode selection, aesthetic direction, brand palette, or photography sourcing (handled by `skills/ux-design/SKILL.md`).
- **Conflict Resolution**: strictly obeys the Canonical Precedence Stack in `skills/ux-design/SKILL.md` (`Accessibility > Surface Mode > Frequency Tier > Visual Polish`).

## Mandatory Engineering Invariants
1. **Six-State Completeness**: every async view handles `idle`, `loading`, `empty`, `partial`, `error` (with recovery action), and `success`.
2. **Async Race & URL Safety**: cancel stale fetches with `AbortController` (or monotonic request ID); keep filters, pagination, tabs, and modal routes in URL search params so refresh/back works.
3. **Motion Physics**: animate only compositor properties (`transform`, `opacity`); never use `transition: all`, `scale(0)`, or `ease-in` on enter; obey `prefers-reduced-motion`; gate hover effects behind `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: apply `font-variant-numeric: tabular-nums` to all counters, timers, prices, and numeric tables; guard `white-space: nowrap` with `overflow: hidden; text-overflow: ellipsis` or horizontal scroll; protect flex/grid children with `min-width: 0` + `overflow-wrap: anywhere` against long CJK/URLs.
5. **Deterministic Verification Before Claiming Done**:
   - Run `python scripts/ui_gate.py check <target> --lang zh-CN --strict-unknown` (exit `0`, `status=PASS`; any `UNKNOWN` item requires L3b/L3c verification).
   - Run `python scripts/ui_runtime_probe.py <url_or_html> --format json` (verify `1440x900` desktop, `820x900` half-screen, `375x812` mobile, and `prefers-reduced-motion: reduce`; never treat `SKIPPED_MISSING_RUNTIME` as `PASS`).
   - Present UI reviews in a `| Before | After | Why |` table citing exact file:line and probe metrics.

## Lazy-Loaded References (Load ONLY When Needed)
- `references/motion-physics.md` — load when implementing transitions, drawers, popovers, tooltips, drag gestures, or reduced-motion fallbacks.
- `references/state-and-resilience.md` — load when implementing async data views, forms, or CJK/dirty-data stress tests.
- `references/interaction-flow.md` — load when implementing modals/drawers, keyboard navigation, focus restoration, browser Back history, form validation, or `aria-live` regions.
- `references/component-data-flow.md` — load when designing component boundaries, state ownership, API/storage schema parsing, async race cancellation, optimistic overlays, or large-list virtualization/pagination.
- `references/rendering-performance.md` — load when optimizing LCP/CLS/INP, image loading priority, CJK font loading, main-thread long-task yielding, layout thrashing, or lazy code splitting.
- `references/review-checklist.md` — load when acting as an independent L3c reviewer verifying contextual rules (`ease-in` entrances, static `animate-pulse`, Surface Mode, real assets, 6-state flows).
- `../ux-design/references/surface-modes.md` — cross-reference `SM-01`–`SM-15` verified archetype invariants when implementing or reviewing a matching page.
- `../ux-design/references/color-and-type.md` — cross-reference §3 shared tokens, control density tiers (`32/38/44px`), and unified breakpoint contract.
