---
name: frontend
description: "Frontend/desktop UI execution: 6-state flows, URL state, AbortController, motion physics, tabular-nums, CJK safety, UI gates. Visual direction: skills/ux-design/SKILL.md."
---

# Frontend Engineering Skill

## Scope & Precedence
- **Owns**: 6-state flows, URL state, `AbortController` races, motion, `tabular-nums`, CJK safety, gates/probes, L3c tables. Visual direction: `skills/ux-design/SKILL.md`.
- **Precedence**: Follow `skills/ux-design/SKILL.md` Conflict Precedence Stack (`Accessibility > Surface Mode > Frequency Tier > Visual Polish`).

## Mandatory Engineering Invariants
1. **Six-State Completeness**: handle `idle`, `loading`, `empty`, `partial`, `error` (with recovery), `success`.
2. **Async Race & URL Safety**: cancel stale fetches via `AbortController`; keep filters/tabs/modals in URL params.
3. **Motion Physics**: animate `transform`/`opacity`/`<=150ms` `filter: blur(2px)`; ban `transition: all`, `scale(0)`, enter `ease-in`; obey `prefers-reduced-motion`; gate hover via `@media (hover: hover) and (pointer: fine)`.
4. **Numeric & Layout Stability**: `tabular-nums` (`data-numeric`/`.kpi-value`/`td.num`); guard `nowrap` (`ellipsis`/`.table-scroll <child>`); `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text; avoid hover y-drift (`>2px`) or half-screen primary action loss.
5. **6-Point Self-Check**: native `<button>`/`<a>`, `Esc` close, focus trap/restore, compositor motion, `Keep-Alive` cleanup, sanitized paste HTML.
6. **High-Risk Guard**: guard billing/delete/submit with IME `Enter` (`UI_IME_ENTER_UNSAFE`: `!e.nativeEvent.isComposing && e.keyCode !== 229`) and (L3c review) async `aria-disabled` + sync `ref` locks, scope label, and integer-cent inputs (never `type="number"`).
7. **Long-Running Jobs (L3c review)**: show real multi-stage progress + observed duration range (and background completion cues when relevant); ban fake progress bars.
8. **Deterministic Gates (Native-First, After Edits)**:
   - Run only when modifying or explicitly auditing/validating UI code (skip on read-only Q&A/diagnosis).
   - Run existing repo gates (`check:architecture`, `check:contracts`, Vitest/tsc) only if `package.json`/`node_modules` exist. **Never run `npm install` or temp `.typecheck/` dirs for standalone files.**
   - Unified/static gate: `python scripts/deliver_gate.py check <target>` (or `ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine`).
   - Runtime probe (`.html`/URLs): `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime --interact --stress`.
9. **Overhaul Preview-First**: extract data/actions only, build standalone 1-screen Before/After HTML preview with plain tradeoffs, edit prod only after Owner sign-off.
10. **Visual Lock & Single-Source CSS**: preserve existing light/dark polarity and tokens (`ux-design` Tier 1); edit canonical CSS/token files directly rather than stacking `*-redesign.css` override layers, and check `820px` fold, IME/paste, and long-word wrap when touching those surfaces.
11. **Workflow-First UI**: design forms and views around user entry state, allowed actions, draft/cancel/error rollback, and forbidden states—never 1:1 CRUD mirrors of raw DB schemas or DTOs; normalize multi-table joins and nullability at the API boundary.

## Lazy-Loaded References
Load a slice only when the current task directly requires that facet:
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
