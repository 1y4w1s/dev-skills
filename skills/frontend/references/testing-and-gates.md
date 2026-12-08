# Frontend Testing, E2E & Negative-Control Gates

> **Load when**: writing frontend unit/integration/E2E tests, Playwright suites, mock layers, or quality-gate fixtures and negative-control (canary) checks.
> **Do NOT load when**: writing pure UI styling (`ux-design`) or non-test application code only.

Framework-agnostic contracts grounded in Kent C. Dodds (*The Testing Trophy*, *Testing Implementation Details*), Testing Library (*Guiding Principles*), and Playwright (*Best Practices*, *Web-First Assertions*). Complements `interaction-flow.md`, `component-data-flow.md`, and `rendering-performance.md` with zero overlap.

## 1. Testing Trophy & Behavior-First Locators
- **Invest where confidence is highest**: let static types/linters/gates catch syntax issues, put primary effort into behavior-driven integration tests (UI + state + routing) and critical-path Playwright E2E flows, and reserve unit tests for pure logic/parsers/edge-case math.
- **User-facing locators first**: query elements the way a real user finds them—`getByRole(role, { name })`, `getByLabel`, `getByPlaceholder`, `getByText`—falling back to `data-testid` only when no unique accessible name exists (e.g., canvas or anonymous container).
- **Zero implementation-detail coupling**: assert only against public user-observable surfaces (**standard ARIA attributes/roles, visible text/row counts, form values, URL**); never assert on private internal state variables, helper call counts, custom internal projection attributes (such as `data-phase`), or brittle positional CSS/XPath chains (`.card > div:nth-child(3)`).

## 2. Web-First Async Assertions & Zero Blind Sleeps
- **Auto-retrying assertions**: wait for async UI convergence via web-first assertions (`expect(locator).toBeVisible()`, `toHaveText()`, `toHaveURL()`) or explicit condition waits (`wait_for_function` / `expect.poll`), never one-shot snapshots after arbitrary delays.
- **Zero hardcoded sleeps**: forbid `waitForTimeout(...)` and `time.sleep(...)` for synchronization; when testing debounce, polling, or timers, use deterministic virtual clocks (`page.clock` / fake timers) or assert on the observable terminal UI state.

## 3. Boundary-Only Mocking & Strict Isolation
- **Mock only external boundaries**: intercept only network/HTTP boundaries (MSW, `page.route`, loopback fixture server), system clocks, or non-deterministic randomness; never mock the module under test's own internal helpers, reducers, or state store.
- **No mock-to-library semantic drift**: unit-test mocks of framework/query hooks must match real runtime defaults (e.g., in TanStack Query v5, `enabled: false` defaults `isPending: true`—mocking `isPending: false` produces false-green unit tests and blank screens on device).
- **Hermetic test isolation**: every test must run in a clean `BrowserContext` / storage / URL state with zero cross-test ordering dependence; running any single test alone, in reverse order, or twice consecutively must yield identical pass results and leave zero temp files, leaked threads, or bound ports behind.

## 4. Negative-Control / Canary Discipline (Anti-False-Green)
- **Full action-matrix negative paths**: cover failure, validation, or cancel paths for **every state-mutating user action** (query, create, update, delete)—never treat a single list-500 test as sufficient negative coverage.
- **Prove every gate and suite can fail**: verify critical E2E suites and quality gates against known-bad canary fixtures (`evals/canaries/ui-slop-before` with `--no-suppress` or invalid form/API payloads) so every core validation and primary error path is proven to fail when broken.
- **Zero fake greens & HTTP runtime parity**: never treat `SKIPPED`, empty test bodies, swallowed `try/catch` assertions, or tautological checks as `PASS`. In repos with native Vitest/Playwright + live browser, prefer native suites + live browser checks; for standalone/API-calling HTML, run `scripts/ui_runtime_probe.py <served-http-url> --require-runtime` (never `file://`; use `--urls` for multi-route and `--save`/`--compare` for baseline diffing).

## 5. Anti-Dogma Guardrails
- **No 100% coverage KPI worship**: do not write meaningless getter tests or internal-state assertions just to inflate line coverage.
- **No giant DOM snapshots**: forbid whole-page or large-subtree HTML snapshot assertions that break on harmless styling edits and train developers to blindly update snapshots.
- **No `data-testid` spam**: if an interactive control lacks a role/label, fix its accessibility semantics first instead of papering over it with `data-testid`.

## 6. 100-Point Testing & Negative-Control Audit Rubric (Static + Execution)
**Measurement protocol**: inspect test source statically, execute the suite twice (normal + reversed order, checking threads/ports/temp files), and run canary failure checks plus `scripts/ui_runtime_probe.py --require-runtime` on the target app.
**Scoring formula**: equal weight across applicable sub-assertions within each dimension (`0/1` binary); `N/A` is permitted **only** when the app itself lacks that surface (with evidence)—never because tests omitted it; `>= 90` PASS:

| Dimension | Weight | Binary Sub-Assertions (Bound Directly to §1–§5) |
|---|---:|---|
| **Behavior-First & Decoupled (§1)** | 25 | (1a) Locators prioritize semantic `role`/`label`/`text` with zero brittle deep positional CSS/XPath chains; (1b) Zero assertions on private internal state, helper call counts, or custom internal projection attributes (`data-phase` rename preserves `100%` pass) |
| **Web-First & Zero Sleeps (§2)** | 20 | (2a) Zero `waitForTimeout` / `time.sleep` blind synchronization calls; (2b) Async assertions use auto-retrying web-first matchers or explicit state convergence waits |
| **Boundary Mock & Isolation (§3)** | 20 | (3a) Mocks stay strictly at external network/clock boundaries (never internal app logic); (3b) Suite passes identically across 2 consecutive runs and reversed test order with zero leaked threads/ports/temp files |
| **Negative-Control Proof (§4)** | 25 | (4a) Every state-mutating action (query/create/update/delete) has explicit failure/validation/cancel coverage; (4b) Canary/negative-control fixtures on core validation & primary error flows are proven to fail when broken (`ui_gate`, `be_gate`, `ui_runtime_probe.py --require-runtime`) |
| **Restraint & Zero Fake Green (§4, §5)** | 10 | (5a) Zero giant DOM snapshot assertions and zero `data-testid` spam on labeled controls; (5b) Zero `SKIPPED`, empty tests, or swallowed assertion exceptions reported as `PASS` (`--require-runtime` enforced) |
