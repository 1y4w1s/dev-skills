---
name: frontend
description: Frontend/desktop UI execution: 6-state flows, URL-as-state, AbortController races, motion physics, tabular-nums, CJK resilience, and UI gates. Visual direction belongs to skills/ux-design/SKILL.md.
---

# Frontend Engineering Skill

## Scope Boundary
- **Owns**: 6-state flows, URL-as-state, race cancellation, motion physics, `tabular-nums`, CJK/dirty-data safety, gate + probe execution, L3c review tables.
- **Does NOT own**: Surface Mode, palette, branding (`skills/ux-design/SKILL.md`).
- **Precedence**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.

## Mandatory Engineering Invariants
1. **Six-State Completeness**: handle `idle`, `loading`, `empty`, `partial`, `error` (recovery action), `success`.
2. **Async Race & URL Safety**: cancel stale fetches with `AbortController`; keep filters, pagination, tabs, modal routes in URL search params.
3. **Motion Physics**: animate compositor properties only (`transform`, `opacity`, `<=150ms` `filter: blur(2px)` per `motion-physics.md`); ban `transition: all`, `scale(0)`, enter `ease-in`; obey `prefers-reduced-motion`; gate hover behind `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: `tabular-nums` on counters/timers/prices (mark `data-numeric`/`data-counter`/`.kpi-value`/`td.num` for `ui_runtime_probe.py`); guard `nowrap` with `ellipsis` or scroll (`.table-scroll <child>`); set `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text.
5. **Deterministic Gates (Native-First Routing)**:
   - If native tests/guards lock layout pixels or motion class names (**Visual Freeze Lock**), separate them from behavior/API guards and confirm authorization to co-update visual assertions on `Tier 1R` redesigns.
   - In repos with native Vitest/Jest/typecheck/architecture guards (`check:architecture`, `check:contracts`) + live browser inspection, run native project gates + live browser verification first; use Python scripts (`ui_gate.py`, `ui_runtime_probe.py`) for standalone HTML/CSS or when native gates are absent.
   - `python scripts/ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine` (exit `0`; syntax-only, requires L3c review).
   - HTML runtime: `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime --interact --stress` (5/5 viewports: `1440/820/375/320px + reduced-motion`, `>=44x44px` mobile hit targets; disclose `SKIPPED_MISSING_RUNTIME` exit `3`).
   - L3c reviews require `Before/After` + `Anti-Slop & Probe` tables (`references/review-checklist.md`).

## Lazy-Loaded References
- `references/motion-physics.md` — transitions, drawers, popovers, drag gestures, reduced-motion.
- `references/state-and-resilience.md` — async views, forms, CJK/dirty-data stress tests.
- `references/interaction-flow.md` — modals, keyboard nav, focus restore, Back history, `aria-live`.
- `references/component-data-flow.md` — state ownership, schema parsing, race guards, virtualization.
- `references/rendering-performance.md` — LCP/CLS/INP, CJK fonts, thrashing, code splitting.
- `references/testing-and-gates.md` — Playwright E2E, boundary mocks, negative-control gates.
- `references/security-boundaries.md` — HTML/MD sanitization, redirects, cookies/CSRF/CSP, `postMessage`.
- `references/i18n-and-compat.md` — `Intl`, RTL/bidi, 200% zoom/320px reflow, Safari/Firefox.
- `references/review-checklist.md` — L3c reviewer tables.
- `../ux-design/references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — `SM-01`–`SM-15`.
- `../ux-design/references/agent-ui-patterns.md` — streaming, scroll-lock, tool pills, HITL.
- `../ux-design/references/color-and-type.md` — §3 shared tokens, `32/38/44px` density, breakpoints.
