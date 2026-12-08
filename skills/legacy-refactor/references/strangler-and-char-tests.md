# Legacy Refactoring: Hotspots, Characterization Tests & Strangler Slices

> **Load when**: untangling god modules, high-coupling legacy code, or multi-step workflows lacking unit tests.
> **Do NOT load when**: writing greenfield modules (`backend`/`frontend`) or fixing an isolated bug (`systematic-debugging`).

## 1. Hotspot Triage Before Touching Code
- **Three signals beat intuition**: prioritize modules where **high line count**, **high caller fan-in** (many imports/callers), and **deep nesting / mixed I/O + business math** overlap.
- **Delete dead code first**: grep callers/references for unused helpers, retired flags, and stale shims; removing dead branches shrinks blast radius for free.
- **Avoid the micro-function trap**: extracting a pure helper is only a win when it isolates a real boundary (I/O vs. pure math, or >=3 callers). Splitting one clear 60-line linear pipeline into five 12-line hops hurts human readability.

## 2. Characterization Tests (Lock Behavior First)
- **Black-box behavior matrix first**: on zero-doc, zero-test legacy code, reverse-engineer an `Input x State -> Output / Swallowed-Exception Fallback` matrix before touching code, then strangle only the targeted seam.
- **Test the public contract, not internal steps**: feed real inputs (HTTP request, CLI args, SQLite temp DB) into the legacy entry point and assert outputs, side effects, and error codes.
- **Capture quirky legacy invariants explicitly**: if callers depend on a specific rounding rule, sort order, or fallback key, lock it in a characterization test first; changing behavior is a separate decision/diff.
- **Keep fixtures minimal**: use the smallest literal payload or temp SQLite DB that exercises each branch.

## 3. Thin-Slice Strangler & Shim Retirement
- **One seam per slice**:
  1. Introduce the clean target helper/module behind the existing boundary.
  2. Route callers through it while characterization + domain tests stay green.
  3. Delete the legacy branch and any temporary re-export shim before closing the task (never accumulate `Compatibility re-export` layers indefinitely).
- **Incremental gating**: run `python scripts/deliver_gate.py check . --diff-base origin/main` (or `HEAD`) so `BE_HIGH_COMPLEXITY_OR_DEEP_NESTING` warnings and blocking gates evaluate only your changed hunks.
