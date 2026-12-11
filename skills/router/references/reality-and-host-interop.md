> **Load when**: Starting a multi-turn, brownfield, or cross-module task, resuming after compaction, working in a repo with its own `AGENTS.md`/`CLAUDE.md`/state map, running under a host with overlapping rules (`akirule`, `ss`), or editing API routes, fetch bridges/proxies, or compiled Worker entrypoints.
> **Do NOT load when**: Answering a pure Q&A lookup or editing an isolated single file with no runtime/host overlap.

# Reality Ledger, Heterogeneous Repos & Host Interop

## 1. Compaction-Safe Reality Ledger & Live Topology
- **Persist outside chat**: On multi-turn or cross-module tasks, write `Live Topology` (`entries → deploy branches → APIs → built workers → lock/state edges`) and `Reality Evidence Ledger` (`Fact | Live/Code Evidence | Blast Surface | [UNKNOWN]`) into the host's external session file (`ss` when available, otherwise the host scratchpad) so compaction never erases runtime facts.
- **Classify & Reference**: Classify each ledger claim as **Live-Observed**, **Code-Deterministic** (with trigger threshold), or **Empirical/Scale-Assumed** (cut speculative hardening without real scale proof). Reference covered ledger items before editing; report each parallel task immediately on completion and flag missing env/creds upfront.
- **Re-anchor on resume**: After any compaction, re-read that persisted ledger before editing or claiming prior state.

## 2. Project-First Anchor (Heterogeneous Repos)
- Before applying `dev-skills` defaults (`docs/INDEX.md`, `deliver_gate.py`), read the target repo's `AGENTS.md`, `CLAUDE.md`, and canonical state map (`User+Project ≥ Skill`).
- Respect repo-specific `.gitignore` boundaries (e.g., local-only `docs/`), test commands, and dirty-file ownership.

## 3. Host Rule Deduplication
- When the host already enforces an overlapping gate (e.g., `akirule` read-only subtraction audit, `ss` session log, `[RULES]` receipt), satisfy the **stricter** requirement once and reuse the host's output/log carrier. Never emit duplicate audit tables or double status logs in the same turn.

## 4. Bridge, Proxy & Worker Runtime Smoke
- Whenever a diff touches **API routes**, **frontend fetch bridges/proxies**, or **compiled Worker/bundle entrypoints**, mocked unit tests + `build` PASS cannot close as `Verified`.
- Attach at least **1 real-process / real-HTTP status proof** across the actual boundary, or explicitly report `NOT_VERIFIED: bridge/runtime`.
