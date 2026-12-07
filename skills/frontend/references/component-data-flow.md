# Component Architecture, State & Data Flow

> **Load when**: designing component boundaries, state layers, API/storage parsing, async race control, optimistic updates, or large-list rendering (`>= 100` rows).
> **Do NOT load when**: picking colors, typography, or Surface Mode (see `ux-design`) or pure focus/keyboard mechanics (see `interaction-flow.md`).

Framework-agnostic contracts grounded in Dan Abramov (*Writing Resilient Components*, *Goodbye, Clean Code*), React/Vue state guides, TanStack Query, Kent C. Dodds (*State Colocation*, *Inversion of Control*, *AHA*), and *Parse, Don't Validate*. Complements `state-and-resilience.md` and `interaction-flow.md` with zero overlap.

## 1. State Ownership & Single Source of Truth (SSoT)
- **Three-tier state split**: remote data belongs to a server-cache/query layer (keyed, invalidatable, retryable), never copied into a global client store with manual `loading`/`error` flags; shareable filters, pagination, and active entity IDs belong in the URL; ephemeral UI state (open popovers, hover, unsaved drafts) stays colocated in the nearest component.
- **Single truth for derived & aggregate data**: never mirror input data into secondary state or hand-patch derived counts/facets in scattered mutation handlers; compute derivable values directly during render, and update server-provided aggregates/facets in the same pure state transition as the list mutation (or mark them `stale` and refetch).
- **Mutually exclusive state models**: replace boolean soup (`isLoading && isError && data`) with a discriminated status union (`idle | loading | empty | partial | error | success` (canonical 6-state enum shared with `state-and-resilience.md`)) so impossible state combinations cannot be represented.
- **Controlled vs. draft boundary**: stateful inputs are either controlled (`value` + `onChange`) or uncontrolled (`defaultValue`). Uncommitted edit buffers (`Draft-then-commit`, `state-and-resilience.md` §1) are valid, but each entity may have only **one** draft source shared across inline and drawer editors—never two drifting draft copies.

## 2. Boundary Parsing & Async Race Safety
- **Parse, don't validate at trust boundaries**: validate and normalize all untrusted inputs (API JSON, URL params, `localStorage`, `postMessage`) once at the data boundary via a schema parser (Zod/Valibot or explicit pure parser) before data enters the UI tree; never pass raw `response.json() as Type` into components.
- **Envelope error vs. row-level partial resilience**: if the response envelope is malformed, enter block `error`; if individual items inside a list have missing/corrupt fields, normalize defaults or isolate bad rows at the boundary so one corrupt record never white-screens the whole list.
- **Read-read AND read-write race cancellation**:
  - Cancel superseded async queries via an actually observed `AbortController.signal` or monotonic request token.
  - **Every local mutation (create/update/delete) must invalidate all in-flight reads** (bump mutation epoch or abort) so an older slow snapshot can never resurrect a deleted item or overwrite a newer edit.
  - After discarding or aborting a stale response, the view must converge to a valid terminal state (never stay stuck in `loading`).
- **Idempotent init & teardown (KeepAlive-safe)**: every module/component that registers timers, listeners, observers, subscriptions, or in-flight fetches must clean them up deterministically on unmount/deactivation (`onDeactivated` / `onActivated` alongside `onMounted` / `onUnmounted` under KeepAlive), and never duplicate DOM `id` attributes across kept-alive views.
- **No split ownership across dual-mounted rails/drawers**: if desktop/mobile rails or drawers mount separately, lift shared draft/selection state to a common parent or store so switching breakpoints never splits state.

## 3. Composition, Resilience & Large-List Scaling
- **Constrained composition over boolean-flag sprawl**: when a reusable container accumulates mutually exclusive layout boolean switches (`showHeader`, `hideFooter`, `variantMode` branches), refactor to constrained compound components or named slots (`Header`/`Body`/`Footer`) rather than adding more flags.
  - Keep fetch/parse logic in the data layer, not scattered in leaf views (config-heavy leaf controls such as inputs or charts may keep flat options).
- **No singleton assumptions on multi-instance components**: never store per-instance UI state in module-level mutable variables for components that may mount multiple times (a single page-root controller is exempt).
- **Viewport-independent bounded DOM**: dynamic lists exceeding ~100–200 rows must use server pagination or virtualization so mounted row count stays `<= visibleRows + fixed overscan` (independent of total dataset size `N`, verified on `2,000+`–`10,000` items).
- **Stable keys & virtual-list focus pin**: any sortable, filterable, mutable, or row-stateful list must key items by stable business ID—never array `index` (static read-only lists exempt).
  - Prefer drawers/modals for editing inside virtualized lists; if inline inputs are mounted in virtualized rows, pin the focused row against scroll unmount, focus scroll-targeted rows only *after* virtual re-render settles, and never steal focus from an active text input when async query results arrive (`interaction-flow.md` §1).

## 4. Anti-Dogma Guardrails & Conflict Precedence
- **AHA / Rule of Three (anti-over-abstraction)**: tolerate two simple repetitions before extracting a shared abstraction; never invent 5-layer `repository -> useCase -> service -> adapter -> store` boilerplate for a simple view, and never shatter a clean `<60`-line component into micro-files.
- **No boundary-check or memo spam**: parse once at the external boundary (trust typed internal props); compute derived values directly in render and add memoization only for measured hot paths or required reference stability.
- **Framework-agnostic mechanisms**: enforce the mechanism, not a specific library—server caching may be TanStack Query, Nuxt `useFetch`, or a lightweight `Map + AbortController` controller; boundary parsing may be Zod or a 15-line pure parser.
- **Optimistic UI vs. Server SSoT**: treat optimistic edits/deletes (`interaction-flow.md` §4) as a short-lived overlay carrying a rollback snapshot; roll back atomically on failure and replace the overlay only with server truth **fetched after the mutation settled** (never an older in-flight response).

## 5. 100-Point Architecture & Data-Flow Audit Rubric (Static + Playwright)
**Scoring formula**: equal weight across all sub-assertions within each dimension, `0/1` binary per sub-assertion; `>= 90` PASS. Assertions bind directly to §1–§4 (never narrow them to one framework):

| Dimension | Weight | Binary Sub-Assertions (Equal Weight Within Dimension) |
|---|---:|---|
| **State Ownership & SSoT (§1)** | 25 | (1a) Single truth for derived data & aggregate/facet counts after mutations; (1b) Discriminated status model (no boolean soup); (1c) URL / server / local / single-source draft split AND controlled inputs stay synchronized with state (e.g., select-all/clear updates every checkbox) |
| **Boundary & Race Safety (§2, §4)** | 25 | (2a) Malformed envelope → `error` & corrupt rows → isolated partial without blank screen; (2b) Read-read race (slow A after B never overwrites B) AND read-write race (in-flight read never resurrects/overwrites local mutation); (2c) Abort/discard proven by zero post-cancel state writes AND view converges to a non-stuck state afterward |
| **Composition & Uncoupled Flow (§3)** | 20 | (3a) Reusable containers avoid boolean-flag sprawl via constrained slots/composition; (3b) Fetch/parse/normalization stays in data layer, separated from view leaves |
| **Large-List Scaling & Keys (§3)** | 20 | (4a) On `2,000+` items, mounted DOM rows stay `<= visibleRows + fixed overscan` (independent of total `N`); (4b) Sort/delete preserves other rows' local input/checked state by business ID without dropping focus to `BODY` on scroll/locate or stealing focus from active text inputs on async arrival |
| **Cleanup & Idempotency (§2, §3)** | 10 | (5a) Repeated view switches & teardown/re-init leave zero growth in active listeners/timers/rAFs; (5b) Zero `console.error`, `pageerror`, or unhandled rejections |
