---
name: frontend
description: "Frontend/desktop UI execution: 6-state flows, URL state, AbortController, motion physics, tabular-nums, CJK safety, UI gates. Visual direction: skills/ux-design/SKILL.md."
---

# Frontend Engineering Skill

## Scope Boundary
- **Owns**: 6-state flows, URL state, AbortController races, motion, `tabular-nums`, CJK safety, gates/probes, L3c tables.
- **Not owned**: Surface Mode, palette, branding (`skills/ux-design/SKILL.md`).
- **Precedence**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.

## Mandatory Engineering Invariants
1. **Six-State Completeness**: handle `idle`, `loading`, `empty`, `partial`, `error` (recovery action), `success`.
2. **Async Race & URL Safety**: cancel stale fetches via `AbortController`; keep filters/tabs/modals in URL params.
3. **Motion Physics**: animate `transform`/`opacity`/`<=150ms` `filter: blur(2px)` only; ban `transition: all`, `scale(0)`, enter `ease-in`; obey `prefers-reduced-motion`; gate hover via `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: `tabular-nums` on numbers (`data-numeric`/`data-counter`/`.kpi-value`/`td.num`); guard `nowrap` with `ellipsis`/`.table-scroll <child>`; `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text; zero hover y-drift (`>2px`) or halfscreen action loss.
5. **6-Point Self-Check**: native `<button>`/`<a>`, `Esc` close, focus trap/restore, compositor-only motion, `Keep-Alive` cleanup (`onDeactivated`/unmount), sanitized paste HTML + newlines.
6. **High-Risk 4-Layer Guard**: guard billing/delete/submit with (a) async disabled lock, (b) scope label, (c) sync `ref` double-click lock, (d) IME `Enter` guard (`!e.isComposing && e.keyCode !== 229`).
7. **Long-Running Jobs**: show real multi-stage progress and historical duration ranges; ban fake progress bars.
8. **Deterministic Gates & Reachability (Native-First)**:
   - **Reachability**: read router/manifest URLs, check proxy/auth, inspect live route screenshots first.
   - **Freeze Lock**: `Tier 1R` follows `../ux-design/references/art-direction-and-iteration.md` §4 (reshape layout/tokens before Layer 2 snapshots).
   - Run native gates (`check:architecture`, `check:contracts`, Vitest) + live browser first; fallback for standalone HTML:
   - `python scripts/ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine` (exit `0`; syntax-only, + L3c).
   - `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime --interact --stress` (5/5 viewports: `1440/820/375/320px + reduced-motion`, `>=44x44px` targets; disclose `SKIPPED_MISSING_RUNTIME` exit `3`).
   - L3c: `Before/After` + `Anti-Slop & Probe` tables (`references/review-checklist.md`).
9. **Overhaul / New-Page Preview-First**: extract data/actions only (drop old skeleton), build standalone real-data Before/After HTML preview, ban AI-slop (left color bars, purple-blue neon, static pulsing dots, repeated headings), refine by subtraction, edit prod only after sign-off.
10. **Human-Habit Check**: verify (or give 30s checklist for) halfscreen layout, `F5` persistence, CJK IME `Enter`, drag-drop miss safety, `Ctrl+V` image/rich-text paste, theme/locale switch.

## Lazy-Loaded References
- `references/motion-physics.md` — transitions, drawers, popovers, drag, reduced-motion.
- `references/state-and-resilience.md` — async views, forms, CJK/dirty-data stress.
- `references/interaction-flow.md` — modals, keyboard, focus, Back history, `aria-live`.
- `references/component-data-flow.md` — state ownership, schemas, races, virtualization.
- `references/rendering-performance.md` — LCP/CLS/INP, CJK fonts, thrashing, splitting.
- `references/testing-and-gates.md` — Playwright E2E, mocks, negative controls.
- `references/security-boundaries.md` — sanitization, redirects, CSRF/CSP, `postMessage`.
- `references/i18n-and-compat.md` — `Intl`, RTL/bidi, 200% zoom/320px, Safari/Firefox.
- `references/review-checklist.md` — L3c reviewer tables.
- `../ux-design/references/surface-modes.md` & `surface-modes-dark-and-editorial.md` — `SM-01`–`SM-15`.
- `../ux-design/references/agent-ui-patterns.md` — streaming, scroll-lock, tool pills, HITL.
- `../ux-design/references/color-and-type.md` — §3 tokens, `32/38/44px` density, breakpoints.
