---
name: rigor-audit
description: 'Upper-funnel workflow for extreme engineering stress-tests: 100x performance profiling, safe codebase subtraction ("delete half without breaking"), converting bug fixes into property-based tests, and finding implicit-invariant counterexamples.'
---

# Rigor Audit & Extreme Stress-Testing (`rigor-audit`)

## Funnel Role & Bypass
- **Role**: Upper-funnel stress-test workflow (`Cross-Cutting`). Activate **only** on explicit requests for 100x perf, aggressive subtraction ("delete half"), bug-to-property hardening, or formal invariant/counterexample audits.
- **Bypass**: Skip for routine features, isolated bugfixes (`systematic-debugging`), or standard refactors (`change-impact`, `legacy-refactor`).
- **Safety Floor**: Never trade away AST/semantic precision, security/anti-tamper checks, or negative-control tests.

## 4-Track Stress-Test Protocol

### 1. Profile Before Optimizing ("100x Faster")
- Measure first with `cProfile`/phase timings on realistic targets; attack structural multipliers (duplicate walks, repeated file reads/AST parses via shared `ScanContext`, sub-second `ProcessPoolExecutor` spawn overhead on Windows) before micro-tuning.
- Re-benchmark after every change; reject optimizations that hurt recall/precision on evals or negative controls.

### 2. Safe Subtraction ("Delete Half Without Breaking")
- Quantify first (`python scripts/hotspot_scan.py check . --top 15`) and scan sibling ASTs for duplicated CLI, parser, locale, walker, and report boilerplate.
- Confirm **Sacred Seams** and list zero-caller deletion candidates for Owner confirmation first (static scans cannot see external webhooks, cron jobs, or unwritten contracts), then delete verified dead code and extract shared glue (`gate_common.py`) while protecting edge-case guards, anti-tamper checks, and negative controls.

### 3. Bug-to-Property Conversion ("Every Fixed Bug -> Property Test")
- Encode universal metamorphic properties (`Hypothesis` or deterministic seeded `random.Random`):
  - **Config Equivalence**: `--exclude`/`--baseline` CLI == repo config == absent target.
  - **Cache Parity**: cached `ScanContext`/daemon == cold scan; `en` == `zh-CN` rule IDs.
  - **Wrapper Invariance**: valid literals/callbacks remain 0-FP under arbitrary whitespace, semicolons, and wrappers.

### 4. Implicit Invariants & Counterexamples ("Prove or Disprove")
- Verify unspoken contracts across the live tree:
  - **Status-Exit Conservation**: `passed == True ⟺ failures == []` (non-blocking items belong in `warnings`).
  - **SSoT Bijection**: `*_RULE_IDS` == locale message keys == documented counts/flags.
  - **Canary Fail-Red**: every `*-before` fixture fails under default commands without hidden flags.
  - **Adversarial Ratchet**: run an adversarial pass after non-trivial writes; promote confirmed bugs into deterministic rules or property tests.
  - **Batch Isolation, Lock Order & Tenant Keys**: isolate per-item exceptions, enforce canonical lock order + bounded pools, and require `user_id`/`tenant_id` on idempotency keys.
- Report every item as `PROVED` (with command) or `COUNTEREXAMPLE` (`file:line` + minimal reproducer).
