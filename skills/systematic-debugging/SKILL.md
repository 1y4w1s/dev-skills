---
name: systematic-debugging
description: Cross-cutting pre-fix debugging workflow for crashes, regressions, flaky failures, and unexpected runtime behavior. Enforces minimal reproduction, evidence-backed root-cause hypotheses, 2-attempt stop-loss, and regression tests.
---

# Systematic Debugging (`systematic-debugging`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow (`Cross-Cutting`). Runs **before** editing code on bugs, regressions, crashes, or flaky tests; pairs with `change-impact` on shared boundaries, activates affected domain skills (`backend`, `frontend`, `storage`, `testing`), and closes via `deliver_gate`.
- **Bypass**: Skip for read-only explanations or greenfield feature work with no failing behavior.

## Mandatory 4-Step Convergence Protocol
1. **Reproduce First (Zero Guess-Patching)**:
   - Verify data, raw logs/wire payloads, and env baseline first (fresh vs. stale data, exact codepoints/encodings rather than guessing from screenshots) before blaming code.
   - Establish a minimal, repeatable failing command, request, or test case before editing; add targeted logging or isolate inputs if not yet reproducible.
2. **Hypothesize With Evidence (`<= 2` Hypotheses)**:
   - Separate **Observed** facts (`file:line`, live logs, DB counts, versions) from **Unchecked** dimensions (`[UNKNOWN]`).
   - Classify honestly as **Live-Observed**, **Code-Deterministic** (exact trigger threshold), or **Empirical/Scale-Assumed**—never disguise high-scale textbook extrapolations as live bugs.
   - **Capability-Error Ladder**: for modality, tool, or permission capability errors, trace `local config declaration -> channel/provider adapter -> upstream model capability` in order and state which layer is verified before blaming the model.
   - State <=2 root-cause hypotheses backed by traces, logs, state diffs, or `file:line`, distinguishing **symptom** from **origin**.
3. **Stop-Loss Rule (`2-Attempt Cap`)**:
   - If a fix fails reproduction twice, **STOP** patching the same symptom; discard the failed patch, challenge caller/state/env assumptions, and load `references/root-cause-checklist.md`.
4. **Fix Root Cause + Regression Guard**:
   - Fix the root cause—never silence exceptions or add speculative fake fallbacks.
   - **Tradeoff Gate (Fault Transfer vs. Elimination)**: when resource limits (OOM, pool, disk, double charge) require rate-limiting/early rejection, keep UX blast radius minimal—never hold a coarse global lock across slow network I/O; scope locks to minimal compute with a short queue and 0–20% `Retry-After` jitter.
   - **2nd-Order Fix Audit**: treat every newly added lock, state flag, or cursor as a bug surface—ban `await`/blocking I/O inside mutation locks (AB-BA deadlock), clear pending locks on `409`/`422`/`503` rejections, check async side-paths, reset copy tails (`RESET`), and verify tests did not pass on an uncompiled fallback or empty-table fast path.
   - Add a targeted regression test and close via unit/syntax check (standalone) or `deliver_gate` (multi-file/repo).

## Progressive Reference Loading
- `skills/systematic-debugging/references/root-cause-checklist.md` — flaky timing, async races, state corruption, env/encoding drift, binary search.
