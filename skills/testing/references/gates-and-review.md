# Test Linters, test_gate.py & L3C-TEST-01..06

> **Load when**: configuring pytest/JS-test linters, running test_gate.py, or executing L3C-TEST-01..06 independent review.
> **Do NOT load when**: designing business contracts or Chaos experiments.

## 1. Native Test Linters & False-Positive Traps
- **Python (Ruff `tool.ruff.lint PT* + S101`)**: Enable `PT*` (per-file-ignore `S101` in `tests/`). Watch-outs: `PT011` forces regex `match=` (anchor with `^...$` or use `pytest.raises(Exc, check=...)` in pytest 8.4+); `PT012` passes nested calls like `parse(load())`, refactor to 1 call inside `with` block.
- **JS/TS (`eslint-plugin-vitest` / `jest` / `playwright`)**: Enable `expect-expect` (add custom PO assertion funcs to `assertFunctionNames`), `no-disabled-tests`, `no-focused-tests`, `no-conditional-expect` (combine with `expect.assertions(N)` for try/catch), `missing-playwright-await`, and `no-wait-for-timeout`. Before auto-fixing `toEqual` to `toStrictEqual`, verify undefined optional DTO fields and class prototypes.
- **Semgrep note**: Default `.semgrepignore` skips `tests/`; pass explicit paths or `--no-git-ignore` when running test-quality rules.

## 2. `scripts/test_gate.py` Honest Static Coverage
- **Enforced Static Invariants**: `TEST_NO_ASSERTION`, `TEST_TRIVIAL_ASSERT`, `TEST_PROCESS_EXIT`, `TEST_UNREASONED_SKIP`, `TEST_SLEEP_WAIT`, `TEST_CONDITIONAL_ASSERT`, `TEST_REAL_ENV_LEAK`, `TEST_DECODE_ERROR`.
- **Not Statically Verifiable**: Semantic assertion strength (mutation score), external mock drift (Pact/Schemathesis), upgrade parity, and CI flakiness rates--verify these during `L3C-TEST-01..06` review.

## 3. Verifiable `L3C-TEST-01..06` Review Protocol (`Writer != Reviewer`)
| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-TEST-01` | Business & Requirement Traceability | Core tests trace to `PRD-xx`/`CAP-xx` invariants, RBAC deny matrix & `BND-xx` | Tests mirror buggy code only, missing negative/RBAC cases |
| `L3C-TEST-02` | Contracts, Fakes & Upgrade Parity | External deps use Testcontainers/Verified Fakes + Pact/OpenAPI gates; migrations replay from prev snapshot with parity | Unverified in-memory mocks or empty-DB `CREATE`-only migration tests |
| `L3C-TEST-03` | Anti-Cheating & Mutation Strength | Read-only regression suites, observed red-to-green, diff-scoped mutation or non-trivial assertions | Weakened assertions, unreasoned skips, or `assert True` |
| `L3C-TEST-04` | Concurrency, Fault Paths & Killswitch | Stateful PBT/DST or race tests for state machines; killswitch & degradation paths tested | Timed `sleep` polling or untested failover/killswitch paths |
| `L3C-TEST-05` | Hermeticity & Flaky Governance | Isolated `HOME`/`TMP`/random port, process-group cleanup, and flaky triage/SLA | Touching real `HOME`, orphan servers, or untracked retries |
| `L3C-TEST-06` | Static Gate & Production Closed-Loop | `test_gate.py` + language linter PASS; post-deploy synthetic probe and postmortem test loop | Missing `test_gate.py` pass or no incident-to-test regression rules |
