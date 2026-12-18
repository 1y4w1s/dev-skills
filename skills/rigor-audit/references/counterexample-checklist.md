# Minimal Counterexample & Falsification Checklist

> **Load when**: stress-testing an architecture, migration, state machine, or bug fix under `rigor-audit` to actively disprove hidden assumptions instead of re-confirming the happy path.
> **Do NOT load when**: doing routine greenfield CRUD, copy edits, or quick lookups.

## 1. Falsification Protocol (Disprove, Don't Re-Prove)
1. List the **key assumptions** the current design or conclusion relies on.
2. For each critical assumption, construct the **smallest counterexample** that breaks it.
3. Classify every finding explicitly into one of three verification states:
   - **`REPRODUCED`**: Observed directly in an authorized isolated environment (attach command/output).
   - **`STATIC_INFERENCE`**: Derived from code/config reading without runtime execution (name exact `file:line` and premise).
   - **`UNVERIFIED`**: Plausible failure mode lacking runtime proof; never report as confirmed.
4. Stay strictly inside authorized isolated environments; do not expand blast radius during verification.

## 2. Priority 7 Failure Surfaces to Attack First
Check these seven non-happy-path surfaces before accepting any "works on my machine" verdict:

| # | Failure Surface | What to Probe |
|---|---|---|
| 1 | **Off-happy-path states** | Empty, null, expired, revoked, half-initialized, or boundary-value inputs |
| 2 | **Reordered operations** | Out-of-order events, retries arriving after completion, double-clicks, or reversed setup/teardown |
| 3 | **Partial success / partial failure** | Write succeeds in store A but fails in store B, or step 2/3 crashes leaving orphan state |
| 4 | **Old + new data coexistence** | Rolling deploys, legacy rows/schemas/caches read by new code (and vice versa) |
| 5 | **Mid-flight user intent change** | User cancels, switches branch/mode, or sends a steering edit while an async run is active |
| 6 | **Misbehaving external dependencies** | Slow hangs (not instant errors), malformed payloads, rate limits, or partial streams |
| 7 | **False-positive existing tests** | Mocks masking real contract drift, weak assertions, or tests that pass even when the invariant is broken |

## 3. Minimal Representative Sample Rule
Before scaling a fix or refactor across a whole codebase, isolate the **single highest-rework uncertainty** and build the cheapest **representative sample** that exercises the real end-to-end seam (never a toy demo that omits the risky link). Expand scope only after the sample confirms the direction holds.
