---
name: rigor-audit
description: 'Upper-funnel workflow for extreme engineering stress-tests: 100x performance profiling, safe codebase subtraction (delete half without breaking), converting bug fixes into property-based tests, and finding implicit-invariant counterexamples.'
---

# Rigor Audit & Extreme Stress-Testing (`rigor-audit`)

## Funnel Role & Bypass
- **Role**: Upper-funnel stress-test workflow (`Cross-Cutting`). Activate **only** on explicit requests for 100x perf, aggressive subtraction, bug-to-property hardening, or formal invariant/counterexample audits.
- **Bypass**: Skip for routine features, isolated bugfixes (`systematic-debugging`), or standard refactors (`change-impact`, `legacy-refactor`).
- **Safety Floor**: Never trade away AST/semantic precision, security/anti-tamper checks, or negative-control tests.

## Stress-Test Protocol

### 1. Profile Before Optimizing (100x Faster)
- Measure first with `cProfile`/phase timings; attack structural multipliers (duplicate walks, repeated AST parses via `ScanContext`, sub-second `ProcessPoolExecutor` spawn on Windows) before micro-tuning. Reject changes that hurt recall/precision.

### 2. Safe Subtraction (Delete Half Without Breaking)
- Quantify first (`python scripts/hotspot_scan.py check . --top 15`) and scan sibling ASTs for duplicated boilerplate.
- Confirm **Sacred Seams** and list zero-caller candidates for Owner confirmation first, then delete verified dead code and extract shared glue (`gate_common.py`) while protecting edge-case guards, anti-tamper checks, and negative controls.

### 3. Bug-to-Property Conversion (Every Fixed Bug → Property Test)
- Encode metamorphic properties (`Hypothesis` or seeded `random.Random`): **Config Equivalence** (CLI == config == absent target), **Cache Parity** (cached == cold; `en` == `zh-CN` rule IDs), **Wrapper Invariance** (0-FP under whitespace/wrappers).

### 4. Implicit Invariants & Counterexamples (Prove or Disprove)
- Verify unspoken contracts: **Status-Exit Conservation** (`passed == True ⇔ failures == []`), **SSoT Bijection**, **Canary Fail-Red** (`*-before` fails by default), **Batch Isolation / Lock Order / Tenant Keys**, and **Cross-Wave Integration & Real Screenshots**.
- **Adversarial Ratchet & Independent 2nd-Order Attack**: after non-trivial writes, run an independent read-only pass (blocking merge until passed) specifically attacking *newly introduced* locks, state machines, idempotency tickets, async side-paths, and tail `RESET`s; promote confirmed bugs into deterministic rules or property tests.
- Report every item as `PROVED` (with command) or `COUNTEREXAMPLE` (`file:line` + minimal reproducer); for non-happy-path falsification, load `skills/rigor-audit/references/counterexample-checklist.md`.

### 5. ROI Subtraction & Reality Triage
- **3-Class Reality Triage**: classify findings into (1) **Live-Observed**, (2) **Code-Deterministic** (with trigger threshold), or (3) **Empirical / Scale-Assumed**. Require a concrete real-world business or runtime metric (row counts, media/scene volume, live errors) for every defensive/preemptive fix; cut speculative items lacking empirical backing.
- **3-Way Friction Triage**: classify UX/ops findings into *Already Fixed*, *Genuine Defect* (`Pain × Surface`), or *Intentional Invariant* (preserve rule; add feedback only).
- **ROI Subtraction Gate**: compare heavy infra (cooldown state machines, greedy layout engines) against stateless/data-driven alternatives and reject over-engineering unless failure data justifies maintenance cost.
