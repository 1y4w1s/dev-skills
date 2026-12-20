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

## 4. High-Frequency Subtle Failure Patterns
Probe these three patterns explicitly whenever reviewing async state machines, concurrency guards, or incident hotfixes:
- **Same-Identity Re-Entry (`A -> B -> A`)**: Comparing only `userId`, `entityId`, or `workerId` fails when the same identity re-enters and a late callback (success *or* error) from the first attempt overwrites the second. Fence writes with a monotonic `generation`, `lease_epoch`, or `request_seq` checked before side effects.
- **Lock-Held Batch Barrier Deadlock**: Entering an early-return/blocked branch while still holding a shared lock or exclusive queue slot and awaiting sibling completion in the same batch causes a silent local hang (process alive, healthcheck green). Release the critical section before awaiting batch aggregation, and re-validate shared state on merge.
- **Temporary Mitigation Exit Contract**: Emergency resource bumps, feature-flag bypasses, or broadened limits restore headroom without fixing growth or root causes. Record `trigger`, `owner`, and `removal_verification_criteria` alongside every temporary mitigation so it neither calcifies permanently nor gets reverted without load parity verification.
