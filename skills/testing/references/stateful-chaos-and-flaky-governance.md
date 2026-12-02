# Stateful PBT, DST, Chaos Fault Injection, Hermeticity & Flaky Governance

> **Load when**: testing concurrency, async state machines, killswitch/failover paths, or diagnosing flaky tests and environment leaks.
> **Do NOT load when**: writing simple static linter configs or pure-UI page-token checks.

## 1. Stateful Property-Based & Deterministic Simulation (DST)
- **Python (Hypothesis `RuleBasedStateMachine`)**: Chain `@initialize`, `@rule`, `Bundle`, and `@invariant`; filter inapplicable rules with `@precondition` instead of `assume()`, and reproduce with reported shrunken sequences.
- **JS/TS (fast-check)**: Implement `ICommand` with `check(model)`, `run(model, real)`, and `toString()`; use `fc.scheduledModelRun` to expose async races.
- **DST Applicability Boundaries**: Use deterministic simulation (TigerBeetle VOPR / MadSim / Antithesis) where consensus, ledgers, or distributed coordination must handle partitions, clock skew, and disk faults. Abstract clock and RNG from day one; use hypervisor-level DST (Antithesis) for legacy multi-container stacks.

## 2. Chaos, Fault Injection & Killswitch Paths
- **Steady-State Hypothesis**: Define measurable steady-state metrics (error rate, P95/P99 latency, throughput) before injecting TCP/message faults (Toxiproxy: latency, reset_peer, timeout, slicing) or Jepsen-like partition nemesis.
- **Test Every Killswitch & Fail-Open Path**: Never ship a global killswitch, feature flag, or degraded fallback that has not been tested in Medium/Large suites (avoid Cloudflare Dec 5 2025 nil-deref and Nov 18 unwrap() panic failures).

## 3. Hermetic Isolation & Flaky Test Governance
- **Hermetic Constraints**: Isolate `HOME`/`USERPROFILE`/`TMPDIR` per suite/run; bind `listen(0)` random ports; forbid real network calls outside `*.live.*`; clean up child process groups in `finally` (never shell=True orphans).
- **No Sleep Polling**: Ban `time.sleep` / `page.waitForTimeout` in tests; use event/signal sync and Playwright web-first auto-retrying assertions.
- **Flaky Triage & SLA (Retry Health)**: Diagnose with 3 scenarios: (1) same VM/DB (concurrency/random), (2) future-shifted clock (DST/leap-year), (3) separate host (order/shared state). Enforce auto-ticketing and revocation of Predictive Test Selection or promote fixes instead of dead-rotten quarantine.
