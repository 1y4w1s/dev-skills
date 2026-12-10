---
name: rigor-audit
description: 'Upper-funnel workflow for extreme engineering stress-tests: 100x performance profiling, safe codebase subtraction ("delete half without breaking"), converting bug fixes into property-based tests, and finding implicit-invariant counterexamples.'
---

# Rigor Audit & Extreme Stress-Testing (`rigor-audit`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow skill (`Cross-Cutting`). Activated **only** when the user explicitly requests performance optimization ("100x faster"), aggressive codebase reduction ("delete half"), property-based hardening of bug fixes, or formal/counterexample invariant audits.
- **Bypass**: Skip for routine feature implementation, isolated bugfixes (`systematic-debugging`), or standard brownfield refactors (`change-impact`, `legacy-refactor`).
- **Safety Floor**: Never trade away AST/semantic precision, security/anti-tamper checks, or negative-control tests to hit speed or line-count targets.

## 4-Track Stress-Test Protocol

### 1. Profile Before Optimizing ("Make This 100x Faster")
- Measure before editing: run `cProfile` / phase timings on realistic large targets first.
- Attack structural multipliers before micro-tuning loops: eliminate redundant directory walks, merge duplicate file reads/AST parses into a single shared `ScanContext`, and avoid sub-second `ProcessPoolExecutor` spawn overhead on small/medium batches (especially on Windows).
- Re-benchmark the same workload after every change; reject optimizations that degrade recall/precision on eval or negative controls.

### 2. Safe Codebase Subtraction ("Delete Half Without Breaking Anything")
- Quantify first: run `python scripts/hotspot_scan.py check . --top 15` and scan AST function signatures across sibling modules to locate duplicated CLI, parser, locale, walker, and report boilerplate.
- Delete dead zero-caller code first, then extract repeated glue into shared infrastructure (`gate_common.py` or equivalent) while keeping public module contracts intact.
- Protected from deletion: language-specific edge-case guards, expiration/anti-tamper checks, and regression/negative-control fixtures.

### 3. Bug-to-Property Conversion ("Every Fixed Bug -> Property Test")
- Never stop at a single literal string regression test when a bug exposes a class of inputs.
- Encode universal metamorphic properties (`Hypothesis` when available, or deterministic seeded `random.Random` generators in zero-dep repos):
  - **Config/CLI Equivalence**: `--exclude` / `--baseline` via CLI == repo config == absent target.
  - **Cache/Context Parity**: cached `ScanContext` / daemon == cold uncached scan; `en` == `zh-CN` rule IDs.
  - **Wrapper/Whitespace Invariance**: valid literals/callbacks remain 0-FP under arbitrary whitespace, semicolons, and multi-statement wrappers.

### 4. Implicit Invariants & Counterexamples ("Prove or Disprove")
- Enumerate unspoken contracts and run automated counterexample probes across the live tree:
  - **Status-Exit Conservation**: `passed == True ⟺ failures == []` (non-blocking findings belong in `warnings`, never `failures`).
  - **SSoT Bijection**: declared `*_RULE_IDS` == locale message keys == documented counts/flags.
  - **Canary Fail-Red**: every `*-before` fixture fails under default documented commands without requiring hidden flags.
  - **Post-Write Adversarial Audit & Mechanical Ratchet**: Immediately after any non-trivial write, run an adversarial pass assuming a hostile caller/runtime; promote every confirmed bug pattern into a deterministic gate rule or property test so it cannot regress.
  - **Batch Fault Isolation**: In multi-item loops/pipelines, never let one item's exception abort the whole batch — isolate per-item failures, persist error state, and continue.
  - **Lock Order, Pool & Tenant-Scoped Idempotency**: Verify canonical lock acquisition order (no AB/BA deadlocks), bounded connection/worker pools, and mandatory `user_id`/`tenant_id` scoping on every idempotency/dedup key.
- Report every finding as `PROVED` (with check command) or `COUNTEREXAMPLE` (with `file:line` and minimal reproducer).
