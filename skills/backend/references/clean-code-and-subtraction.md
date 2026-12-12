# Clean-Code Subtraction, Anti-Defensive-Bloat & Test Integrity

> **Load when**: writing, refactoring, or reviewing any backend code or backend test suite across all tiers (`Tier 1`–`Tier 3`).
> **Do NOT load when**: drafting product scope (`prd`) or high-level C4 diagrams (`arch`) without code changes.

## 1. Anti-Defensive-Bloat & Error-Masking Ban
- **Validate once at system boundaries, trust typed internals**: parse and normalize untrusted inputs (HTTP, CLI, env, files, third-party APIs) at the entry boundary; never scatter redundant `if x is None: return {}`, `isinstance(...)`, or impossible-state fallbacks inside internal functions.
- **No stress-test defensive bloat in core domain**: when hardening against dirty-data stress tests, enforce schema/type rejection strictly at the outer boundary and keep internal domain functions clean and unpadded (never add `isinstance`/`getattr(..., default)`/silent empty fallbacks inside trusted domain layers).
- **Zero silent error masking**: forbid bare `except:` and silent `except Exception` blocks (`pass`/`continue`/`return None/[]/{}`) (`BE_BARE_OR_SILENT_EXCEPT`). Let programmer bugs fail loudly; map expected operational errors centrally at the boundary.
- **Zero silent fake-data fallbacks**: never return mock/empty data pretending a failed DB or external API call succeeded.

## 2. Subtraction Over Abstraction & Replace-Don't-Accumulate
- **Replace, don't accumulate**: when superseding an old code path, delete the replaced path and dead flags in the same change (prefer net-negative diffs over keeping old + new branches side by side).
- **Rule of Three (ban wrapper sprawl)**: never create 1-line pass-through layers (`Router -> Facade -> Manager -> Service -> RepositoryImpl`) or single-implementation interfaces until >= 3 call sites or an explicit swap boundary justify the abstraction.
- **Search before creating (anti-duplication)**: inspect existing modules before writing a new helper; reuse or extend canonical helpers instead of copy-pasting variants or creating `utils.py` / `helpers.py` dumping grounds.
- **Zero hallucinated dependencies (Slopsquatting defense)**: prefer stdlib and already-installed packages; any new dependency in manifest/lockfile diff MUST cite verified source repo, maintainer, and pinned version in the PR/handoff.

## 3. Human & AI Readability Floor
- **Guard clauses (`<= 3` nesting levels)**: return early on invalid/terminal cases so the primary happy path stays left-aligned and linear.
- **Focused functions & domain naming**: keep each function to one cohesive responsibility (extract pure domain helpers when a function mixes I/O, parsing, and business math past ~50 lines); ban vague names (`process_data`, `handle_item`, `do_work`).
- **Delete narrating comments**: never write comments restating code (`# fetch user`, `# increment counter`); keep comments strictly for non-obvious **why**, external contracts, or invariants.
- **Small reviewable diffs**: deliver atomic, narrowly scoped changes; never bundle 800-line unrelated refactors into a feature or bugfix PR.

## 4. Test Integrity & Prod-to-Test Proportionality
- **Test real boundaries, not mock choreography**: test against real SQL/SQLite/temp files, real serialization, and real state transitions — reserve mocks strictly for external third-party APIs you do not control.
- **Ban mock-heavy false confidence**: never write brittle tests asserting private helper call counts that break on every safe refactor while letting broken SQL or schema drift pass.
- **Keep tests concise & DRY**: use table-driven (`parametrize` / subTest) matrices for edge cases instead of copy-pasting 15 near-identical test functions.
- **Zero test branches in production code**: forbid `TESTING`/`TEST_MODE` branches in production modules (`BE_PROD_TEST_MODE_BRANCH`).
