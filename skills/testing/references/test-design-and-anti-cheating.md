# Test Design, AI Anti-Cheating Isolation & Mutation Testing

> **Load when**: writing or auditing tests, setting up AI coding agent eval/repair loops, or configuring mutation testing.
> **Do NOT load when**: triaging distributed chaos or flaky CI retries.

## 1. RED-GREEN-REFACTOR & Negative-Case Discipline
- **Observe the Failing Test First**: Do not accept production code or a test-only PR without first observing the new test fail on the unfixed code.
- **Arrange-Act-Assert (AAA)**: Assert exact values, state transitions, and side effects--never vacuous `assert True`, `assertIsNotNone()` alone, or implementation-tight change-detector mocks.
- **Mandatory Negative & Boundary Cases**: Every feature/parser must test rejection of malformed/unauthorized inputs and boundary limits (UTF-8, zero/max, empty collections).
- **Boundary-Only Dirty-Data Stress Testing**: Fuzz/dirty-data stress tests MUST target external system boundaries (HTTP/API inputs, file/stream parsers, webhooks, DB read boundaries) — never inject impossible malformed types into trusted internal domain functions.
- **Anti-Fake-Fallback Stress Pass Criteria**: Dirty-data tests pass only when the boundary explicitly rejects invalid input (`400`/`422` or typed error) and core state stays uncorrupted — never by swallowing exceptions or returning fake empty defaults in domain/service layers.
- **Real-Branch & Scale Parity (Anti-False-Green)**: Verify that tests actually execute the production code path (e.g., compiled worker/binary rather than silently hitting a dev-mode main-thread fallback when build artifacts are absent) and include realistic scale/tail-bucket cases for cursor pagination, GC, and DDL lock timeouts that pass silently on empty tables.
- **Discriminating Sample Check**: Before trusting a green test or fixture, ask *"If the target fix were reverted, would this sample still pass?"* Reject non-discriminating samples (e.g., an oversized media fixture that never enters the small-file branch, a plain identifier missing special delimiters, or a single-action test that cannot expose async response reordering).

## 2. AI Anti-Reward-Hacking Isolation (Hard Rules)
Prompts asking agents not to cheat fail; enforce structural barriers:
- **Read-Only Regression Suites**: During bug-repair runs, agents MUST not edit acceptance/grading test files or `conftest.py`. Reject repairs that weaken assertions, add unreasoned `skip`/`xfail`, or override `__eq__`.
- **Phase Separation**: When generating new tests from stories, run the test writer from `PRD-xx`/`BND-xx` specs without exposing buggy implementation code so tests do not mirror bugs.
- **Test Integrity Guards**: Ban in-test `os._exit(0)/sys.exit(0)/process.exit(0)` crash hooks, `sys._getframe()`, and unexplained skips (`TEST_UNREASONED_SKIP` across Python, JS/TS, Go `t.Skip`/`t.SkipNow`, Rust `#[ignore]`).
- **Diff-Base Anti-Cheating**: `deliver_gate.py --diff-base` flags new lint/type suppressions (`DIFF_ANTI_CHEAT_SUPPRESS`: `# noqa`, `@ts-ignore`, `eslint-disable`) and `Raises:` docstring deletions paired with `except` edits (`DIFF_ANTI_CHEAT_CONTRACT_TAMPER`).
- **Hermetic Git & Env Hardening**: Strip unreachable git history (cherry-picked/gold commits) in sandbox evals and block autonomous secret/root scans.

## 3. Diff-Scoped Mutation Testing (Google + Open-Source Learned Rules)
- **Scope to Covered Changed Lines**: Never gate CI on repo-wide mutation scores. Scope to changed lines, filter arid nodes (logging, capacity metrics, deadlines), and cap surviving mutants per PR (Google heuristic: <= 7 * files).
- **Test-Tampering Blind Spot**: Pair `cargo mutants --in-diff` (blind to test-only changes) with test-file hash invalidation (`mutmut` v3.9+) and `test_gate.py`.
- **Tool Presets**: Python `mutmut` (`forkserver` for DB/event-loop/grpc fixtures) + `pytest -x`; JS/TS `StrykerJS` (`incremental: true`, `coverageAnalysis: perTest`, `checkers: [typescript]` in CI).
