# State Flows, Dirty-Data Resilience & Review Format

> **Load when**: building data-driven views, forms, async filters, CJK/i18n layouts, or conducting a frontend UI review.
> **Do NOT load when**: choosing brand colors or writing marketing copy.

## 1. Six-State & Async Race Discipline
- **All 6 states required**: `idle`, `loading` (layout-matched skeleton with `aria-busy="true"`), `empty` (states what is missing + 1 clear next action), `partial` (graceful per-card degradation), `error` (plain-language cause + retry button, never a dead end), `success`.
- **Race protection**: every search/filter/tab fetch must cancel superseded requests via an actually observed `AbortController.signal` or discard stale/pre-mutation responses via monotonic version tokens so older responses never overwrite newer reads or local mutations.
- **Account-switch & scope-epoch isolation**: bind non-abortable async callbacks (saves, uploads, `401` sign-out handlers) to the `accountId` / `scopeEpoch` captured when the action started so a stale response never overwrites the new account's cache or signs out the new session; reset or partition module-level singleton drafts and upload queues on account switch.
- **URL-as-state**: persist filter, sort, search query, page, and active tab in URL query parameters; Back/Forward and page reload must reproduce the same view.
- **Draft-then-commit**: keep slider/drag/form edits in local draft state and commit once on explicit save/drop/Enter so Cancel never needs an undo hack.
- **Reversible additive controls & logarithmic stepping**: any stateful recorder, queue, or filter stack must provide a 1-click `Clear`/`Reset` path back to the empty state, and logarithmic sliders/knobs (frequency, zoom, gain) must step multiplicatively (`val * ratio`) on keyboard arrows rather than linearly by `max * k`.

## 2. Numeric Stability & Dirty-Data Stress Checklist (`break-ui`)
Before marking any view done, test it against hostile data:
- **Dynamic numbers**: apply `font-variant-numeric: tabular-nums` to counters, timers, currency, percentages, and table columns; annotate dynamic elements with `data-numeric`, `data-counter`, `.kpi-value`, or `td.num` (e.g. `<span data-counter style="font-variant-numeric: tabular-nums">1,234</span>`) so `ui_runtime_probe.py` verifies them alongside numeric `td` / `[role="cell"]` cells.
- **Overflow & CJK/long-URL defense**:
  - Flex/grid text containers must set `min-width: 0` + `overflow-wrap: anywhere` (or `break-words`) so unbroken 300-char URLs or German/CJK strings never trigger horizontal scroll.
  - Never use `white-space: nowrap` without pairing `overflow: hidden; text-overflow: ellipsis` or an explicit horizontal scroll wrapper (`overflow-x: auto`); when the scroll wrapper is created dynamically in JS, scope child `nowrap` CSS selectors under the wrapper (e.g. `.table-scroll th`, `.table-scroll .status-pill`) so `ui_gate.py` recognizes the scroll ancestor statically.
- **Cardinality extremes**: verify `0` items, `1` item, and `10,000` items (pagination or virtualization; never render unbounded DOM lists).
- **Hover bridge & stable geometry**: hover-revealed menus must share parent hover scope with inner padding (no dead gap where moving the cursor closes the menu), and hover states must never toggle layout-shifting `display: block` on action buttons ("click A, opens B").
- **DOM & transition traps**:
  - For `contentEditable` editors, render placeholders as an `aria-hidden` sibling outside the editable node (never `:empty::before` inside it, which traps the caret at the placeholder's end).
  - For `keepMounted` panel transitions, capture the leaving panel synchronously before unmount/hide (not in `useEffect`, which flashes 1 black frame); on submit actions from a history/preview viewer, lock the viewed target at submit time instead of re-reading the latest list item.
- **Non-distorting SVG charts**: render axis labels and peak callouts as real HTML outside pure-vector `<svg preserveAspectRatio="none">` plots so typography never stretches across `1440px` and `820px`.
- **Mobile-native viewport & input hygiene**: use `100dvh` (not `100vh`) for full-height shells, `padding-bottom: env(safe-area-inset-bottom)` on sticky bottom bars, and `font-size: max(16px, 1rem)` on `<input>`/`<select>`/`<textarea>` so mobile Safari never auto-zooms on focus.
- **Loading width lock**: async submit buttons switching labels (e.g. `Generate` -> `Generating...`) must lock width or crossfade icons in-place so adjacent controls never shift.
- **Scrollbar gutter hygiene**: avoid reserving a visible `scrollbar-gutter: stable` notch on full-bleed rows when the list does not overflow; use it only on scrolling containers where layout-shift prevention outweighs edge alignment.
- **Scoped ergonomics (check only where applicable)**:
  - Half-screen workbench (`1920` half-screen `~820px` fold): keep primary actions reachable without vertical clipping.
  - Rich/chat/upload inputs: support clipboard image paste (`clipboardData.items`/`files`, e.g. WeChat screenshots) alongside sanitized HTML paste.
  - Long-running jobs: surface tab-switch completion cues (`document.title` badge / `aria-live` / Notification when permitted).
  - Multi-language/Cyrillic long strings: ensure `min-width: 0` + `overflow-wrap: anywhere` so Russian/German/CJK text wraps instead of overflowing.

## 3. Mandatory Frontend Review Output Format
Every UI/frontend review must report concrete changes in this table (no vague praise):

| Before | After | Why |
|---|---|---|
| `file:line` — exact defect or metric | exact fix applied | user-visible or measurable impact |
