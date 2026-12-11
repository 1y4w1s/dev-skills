---
name: systematic-debugging
description: Cross-cutting pre-fix debugging workflow for crashes, regressions, flaky failures, and unexpected runtime behavior. Enforces minimal reproduction, evidence-backed root-cause hypotheses, 2-attempt stop-loss, and regression tests.
---

# Systematic Debugging (`systematic-debugging`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow skill (`Cross-Cutting`). Runs **before** editing any code when fixing bugs, regressions, crashes, or flaky tests; pairs with `change-impact` if the fix touches shared boundaries, then activates the affected domain skills (`backend`, `frontend`, `storage`, `testing`) and closes via `deliver_gate`.
- **Bypass**: Skip for read-only explanations or greenfield feature work with no failing behavior.

## Mandatory 4-Step Convergence Protocol
1. **Reproduce First (Zero Guess-Patching)**:
   - Verify data, raw logs/wire payloads, and environment baseline first (fresh vs. legacy/stale data, exact codepoints/encodings rather than guessing regexes from screenshots) before blaming code from a symptom.
   - Establish a minimal, repeatable failing command, request, or test case before editing any file.
   - If the failure is not yet reproducible, add targeted logging or isolate inputs first—never edit code on a hunch.
2. **Hypothesize With Evidence (`<= 2` Hypotheses)**:
   - State **Observed** facts (`file:line`, live logs, DB row counts/scale, installed versions) separately from **Unchecked** dimensions (`[UNKNOWN]`—probe before assuming).
   - Classify each issue honestly as **Live-Observed**, **Code-Deterministic** (state the exact trigger threshold/probability), or **Empirical/Scale-Assumed**—never disguise high-scale textbook extrapolations as live bugs; check actual scale/row counts before prescribing heavy ops/infra fixes.
   - State at most two concrete root-cause hypotheses backed by observed stack traces, logs, state diffs, or exact code paths (`file:line`).
   - Distinguish the **symptom** (where it crashed) from the **origin** (where invalid state or timing entered).
3. **Stop-Loss Rule (`2-Attempt Cap`)**:
   - If a fix fails reproduction twice, **STOP** patching the same symptom.
   - Discard the failed patch, challenge your assumptions about callers/state/environment, and load `references/root-cause-checklist.md`.
4. **Fix Root Cause + Regression Guard**:
   - Fix the underlying cause—never silence exceptions (`except Exception: pass`) or add speculative fake fallbacks (`BE_BARE_OR_SILENT_EXCEPT`).
   - **Tradeoff Gate (Fault Transfer vs. Elimination)**: If the root issue is a physical resource limit (OOM, pool exhaustion, disk, duplicate charge) that must be transferred into rate-limiting/early rejection, explicitly verify the UX blast radius is minimal—never hold a coarse global lock across slow network I/O or unrelated lightweight inputs; scope locks to the minimal compute section with a short queue and 0–20% `Retry-After` jitter.
   - **2nd-Order & Half-Baked Fix Audit**: Attack every *newly added* lock, state flag, idempotency ticket, or cursor as a new bug surface—ban `await`/blocking I/O inside mutation locks (AB-BA deadlock), ensure `409`/`422`/`503` rejection branches clear pending client/state locks, check async side-paths and background queues, copy tail resets (`RESET`), and verify tests did not pass on an uncompiled dev fallback or empty-table fast path.
   - Add a targeted regression test proving the failure cannot silently return, then verify with the relevant check (unit/syntax tests for standalone files; `deliver_gate` for multi-file/repo work).

## Progressive Reference Loading
| Task Facet | Load Reference |
|---|---|
| Flaky timing, async races, state corruption, env/encoding drift, binary search | `skills/systematic-debugging/references/root-cause-checklist.md` |
