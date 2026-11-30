# Interaction Flows, Keyboard & Accessibility Mechanics

> **Load when**: implementing modals, drawers, command palettes, lists/tabs/menus, forms, browser history sync, drag/swipe gestures, or live status regions.
> **Do NOT load when**: picking colors, typography, or Surface Mode (see `ux-design`).

Grounded in W3C WAI-ARIA APG, WCAG 2.2 (`2.4.11`, `2.5.7`), and headless UI standards (React Aria / Radix). Complements (zero overlap with) `state-and-resilience.md` and `motion-physics.md`.

## 1. Focus Lifecycle & Modal Isolation
- **Inert background**: while a modal, confirm dialog, or blocking drawer is open, mark underlying `#main`, sticky topbars, `.skip-link` (place inside the inert root or toggle `inert` directly), and lower drawers `inert` so neither `Tab` nor programmatic focus escapes behind the overlay.
- **Safe default focus**: destructive confirmation dialogs must focus the safe **Cancel** button or confirmation input on open—never `autofocus` the destructive button (`UI_DANGER_AUTOFOCUS`).
- **Deterministic close return**: closing an overlay, completing a retry/refresh, deleting the active item, or disabling a boundary button must preserve focus on a valid target—**never drop focus to `document.body`**:
  - Never save `document.body` as a trigger origin (e.g., on deep-link modal open); transfer focus *before* setting `disabled` on the currently focused button (or use `aria-disabled`).
  - Restore focus explicitly after retry/refresh DOM replacement; in virtualized lists, pin any focused row against scroll unmount and focus scroll-targeted rows only after virtual re-render settles.
  - Never steal focus from an active text input when async search/query results arrive.
- **Focus not obscured (WCAG 2.2 `2.4.11`)**: apply `scroll-margin-top` / `scroll-margin-bottom` on focusable items so `Tab` scrolling never hides the active element behind sticky topbars or mobile bottom tab bars.

## 2. Browser History Stack Hygiene
- **Push vs. Replace**: use `history.pushState` only for meaningful view transitions (opening a detail view, switching primary tabs); use `history.replaceState` for transient cancels (canceling a confirm modal), debounced search input, and normalizing stale/deleted IDs on `popstate`.
- **Single-Back invariant**: pressing browser `Back` once must produce one visible state regression—never a no-op click or a ghost URL pointing to a deleted resource.

## 3. Keyboard Navigation & Single-Stop Discipline
- **Roving Tabindex (WAI-ARIA APG)**: composite widgets (tabs, toolbars, menus, command lists) occupy **1 Tab stop**; move internally with `Arrow` / `Home` / `End`, activate with `Enter`/`Space`, dismiss with `Escape`.
- **One interactive stop per row**: never place two identically-named interactive controls on the same row (e.g., a row button plus a clickable chevron button); mark decorative chevrons `aria-hidden="true"`.
- **Shortcut yielding**: single-key global shortcuts (`/`, `G`, `D`) must ignore events when focus is inside `input`, `textarea`, `select`, or `[contenteditable]`.
- **Dragging alternatives (WCAG 2.2 `2.5.7`)**: every drag-to-reorder, slider, or swipe-to-dismiss gesture must expose a single-pointer click/tap and keyboard alternative (e.g., move buttons or close button).

## 4. Form Validation, Dirty Guards & Optimistic Rollback
- **Reward early, punish late**: do not show inline validation errors before first `blur` or explicit submit; once invalid, clear the error immediately on `input` as the user fixes it.
- **Dirty leave guard**: warn before closing a drawer or navigating away from unsaved edits.
- **Atomic optimistic rollback**: if an optimistic mutation fails, roll back UI state atomically, display a plain-language reason, and preserve the user's draft text so work is never lost.

## 5. Semantic Controls & Live-Region Restraint
- **Native semantics first**: use `<button>` for actions and `<a href>` for navigation—never attach click handlers to bare `<div>`/`<span>` without `role` + `tabindex` + keyboard activation (`UI_DIV_CLICK_NO_SEMANTICS`).
- **Quiet live regions**: never attach `aria-live` to high-frequency typing counters (e.g., live search hit counts); reserve `aria-live="polite"` for low-frequency action outcomes (saved, deleted, retried) and `role="alert"` for blocking errors.

## 6. 100-Point Interaction Audit Rubric (Playwright)
Equal weight across sub-assertions within each dimension (`0/1` binary); `>= 90` PASS:

| Dimension | Weight | Pass Assertions (0/1 Binary Checks) |
|---|---:|---|
| **Keyboard & Focus Visibility** | 30 | Full mouse-free traversal (`Tab`/`Arrow`/`Enter`/`Esc`), zero duplicate row buttons, zero sticky-chrome focus occlusion (`2.4.11`) |
| **Focus Lifecycle & Isolation** | 25 | Background `inert === true` when modal open, safe initial focus, `document.activeElement !== document.body` after close/delete/retry |
| **History Stack Hygiene** | 20 | Open → Cancel → `history.back()` changes visible state; deleting active item + `Back` yields valid URL; deep-link refresh restores view |
| **Forms, Drag Alt & Rollback** | 15 | No premature pre-blur error, dirty close guard works, failed submit preserves input + rolls back, every drag has click/key fallback (`2.5.7`) |
| **Semantics & Live Restraint** | 10 | Zero bare `<div onclick>`, zero `aria-live` on keystroke counters, all icon buttons have accessible names |
