---
name: frontend
description: "Frontend/desktop UI execution: 6-state flows, URL state, AbortController, motion physics, tabular-nums, CJK safety, UI gates. Visual direction: skills/ux-design/SKILL.md."
---

# Frontend Engineering Skill

## Scope & Precedence
- **Owns**: 6-state flows, URL state, `AbortController` races, motion, `tabular-nums`, CJK safety, gates/probes, L3c tables. Visual direction: `skills/ux-design/SKILL.md`.
- **Precedence**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.

## Mandatory Pre-Edit Invariants
1. **Six-State**: handle `idle`, `loading`, `empty`, `partial`, `error` (with recovery), `success`.
2. **Async & URL**: cancel stale fetches via `AbortController`; keep filters/tabs/modals in URL params.
3. **Motion**: animate `transform`/`opacity`/`<=150ms` `filter: blur(2px)`; ban `transition: all`, `scale(0)`, enter `ease-in`; obey `prefers-reduced-motion`; gate hover via `@media (hover: hover) and (pointer: fine)`.
4. **Layout**: `tabular-nums` on numbers; guard `nowrap` (`ellipsis`/`.table-scroll <child>`); `min-width: 0` + `overflow-wrap: anywhere` on flex/grid text; no hover y-drift (`>2px`) or half-screen primary action loss.
5. **Interactive**: native `<button>`/`<a>`, `Esc` close, focus trap/restore, `Keep-Alive` cleanup, sanitized paste HTML.
6. **High-Risk**: guard billing/delete/submit with IME `Enter` (`!e.nativeEvent.isComposing && e.keyCode !== 229`), async `aria-disabled` + sync `ref` locks, scope label, integer-cent inputs (never `type="number"`).
7. **Long Jobs**: show real multi-stage progress + duration range; ban fake progress bars.
8. **Workflow-First UI**: design around entry state, allowed actions, draft/cancel/error rollback, and forbidden states—never 1:1 CRUD mirrors of DB schemas; normalize joins/nullability at API boundary.
9. **Visual Lock**: preserve light/dark polarity and tokens (`ux-design` Tier 1); edit canonical CSS/token files directly (no `*-redesign.css` overrides), checking `820px` fold, IME/paste, and wrap.
10. **Overhaul Preview-First**: extract data/actions only, build 1-screen Before/After HTML preview with tradeoffs, edit prod only after Owner sign-off.

## Post-Edit Gates (`deliver_gate` / `ui_gate`)
- Run only on UI edits/audits; run repo gates (`check:architecture`, `check:contracts`, Vitest/tsc) only when `package.json`/`node_modules` exist (never `npm install` or `.typecheck/`).
- Static: `python scripts/deliver_gate.py check <target>` (or `ui_gate.py check <target> --lang zh-CN --strict-unknown --doctrine`).
- Runtime (`.html`/URLs): `python scripts/ui_runtime_probe.py <url_or_html> --format json --require-runtime --interact --stress`.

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
