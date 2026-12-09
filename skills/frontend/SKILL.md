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
2. **Async Race & URL Safety**: cancel stale fetches via `AbortController`; keep filters/tabs/modals in URL params.
3. **Motion Physics**: animate `transform`/`opacity`/`<=150ms` `filter: blur(2px)` only; ban `transition: all`, `scale(0)`, enter `ease-in`; obey `prefers-reduced-motion`; gate hover via `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: `tabular-nums` on counters/timers/prices (mark `data-numeric`/`data-counter`/`.kpi-value`/`td.num` for `ui_runtime_probe.py`); guard `nowrap` with `ellipsis` or scroll (`.table-scroll <child>`); set `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text; preserve consistent card/form/long-form alignment without hover layout shift (`>2px` y-drift) or halfscreen action evaporation.
5. **Frontend 6-Point Self-Check**: Verify native interactive semantics (`<button>`/`<a>`), `Esc` dismissal, focus restoration/trapping, compositor-only animations, `Keep-Alive` effect cleanup (`onDeactivated`/unmount), and sanitized clipboard/paste HTML + newline preservation.
6. **Paid / High-Risk Action 4-Layer Guard**: Guard billing/delete/submit with (a) async disabled lock, (b) explicit scope indicator, (c) sync `ref` double-click lock, (d) IME guard (`!e.isComposing && e.keyCode !== 229`) on `Enter`.
7. **Long-Running Workspace Infrastructure**: Report real multi-stage progress and recent historical duration ranges; ban fake progress bars.
8. **Deterministic Gates & Reachability (Native-First)**:
   - **Pre-Flight Reachability**: Read router/manifest URLs, verify proxy/auth, inspect live screenshots of every route before review.
   - **Visual Freeze Lock**: On `Tier 1R`, follow `../ux-design/references/art-direction-and-iteration.md` §4 (reshape layout/tokens first, then update Layer 2 snapshots).
   - Run native gates (`check:architecture`, `check:contracts`, Vitest) + live browser first; use `ui_gate.py`/`ui_runtime_probe.py` for standalone HTML or when absent. Static gates check syntax/tokens/contrast only.
   - `python scripts/ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine` (exit `0`; syntax-only, requires L3c review).
   - HTML runtime: `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime --interact --stress` (5/5 viewports: `1440/820/375/320px + reduced-motion`, `>=44x44px` mobile hit targets; disclose `SKIPPED_MISSING_RUNTIME` exit `3`).
   - L3c reviews require `Before/After` + `Anti-Slop & Probe` tables (`references/review-checklist.md`).
9. **Overhaul / New-Page Preview-First**: When asked to overhaul or build a core UI, extract data/action inventory only (drop the old layout skeleton), produce a standalone real-data Before/After HTML preview, ban AI-slop tells (meaningless left color bars, purple-blue neon gradients, static pulsing dots, repeated headings), refine by subtraction, and edit production files only after visual sign-off.
10. **Human-Habit Black-Box Check**: Before UI handoff, verify (or hand off a 30s checklist for) half-screen layout, `F5` refresh persistence, CJK IME `Enter`, drag-and-drop miss safety, `Ctrl+V` screenshot/rich-text paste, and theme/locale switch.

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
