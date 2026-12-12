---
name: change-impact
description: Brownfield pre-edit blast-radius workflow for shared helpers, API contracts, database schemas, core configs, and multi-module refactors. Maps callers/consumers, activates required domain skills, and enforces reversibility-gated confirmation.
---

# Change Impact & Blast Radius (`change-impact`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow (`Cross-Cutting`). Runs **before** editing shared code, schemas, APIs, or configs; maps blast radius and **activates** touched domain skills (`backend`, `storage`, `frontend`, `security`, `testing`, `release`).
- **Bypass**: Skip for read-only lookups or isolated new files changing no shared symbol, contract, or schema.

## Mandatory Pre-Flight & Blast-Radius Protocol
0. **Project-First Anchor & Pre-Flight (`scripts/preflight_probe.py`)**:
   - Read the repo's `AGENTS.md`/`CLAUDE.md`/canonical state map (respecting `.gitignore` boundaries and dirty-file ownership) before applying `dev-skills` defaults.
   - Then run `python scripts/preflight_probe.py --root . [--url <api_or_health>] [--port <db_or_dev>]` on integrated/brownfield apps; if exit code is `2` (`BLOCKED_AUTH` / `UNREACHABLE`), **STOP** and fix the environment/auth before writing code or fixtures, and record `dirty_files` as off-limits.
1. **Map Blast Radius (`rg` / AST / `git diff`)**:
   - Search callers, imports, downstream consumers (UI, fetch bridges/proxies, jobs, webhooks), schema boundaries, tests, and persisted state outliving the process.
   - For brownfield UI refactors (only when reshaping UI architecture), inventory KeepAlive `id` collisions, dual-mounted rail/drawer splits, and apply `ux-design/references/art-direction-and-iteration.md` §4.
   - **Deprecation / State-Machine Closure**: when replacing an old channel or modifying a state machine, bind UI hint copy + cross-module tool semantics + lock whitelists + manual recovery actions into one acceptance checklist so users cannot get trapped in a cross-panel deadlock.
2. **Activate Required Domain Skills**: Load every domain `SKILL.md` touched by the blast radius (e.g., API + schema activates `backend` + `storage` + `testing`).
3. **Reversibility-Gated Action**:
   - **Reversible internal changes** (in-repo callers/tests only): Print impact list, update all callers/tests together, run `deliver_gate`.
   - **Irreversible or contract-breaking** (public API, DB drops/renames, auth/billing, ambiguous semantics): **STOP** and present impact + options for Owner confirmation.

## Brownfield 7-Scenario Decision Gate
1. **God-Function Fix**: Add characterization test first, extract only affected slice, leave rest untouched.
2. **3-Patch Breaker**: If >=2 defensive layers already fail, collapse into explicit single-pass states instead of adding a 3rd `if/try`.
3. **Shared Helper (>=2 Callers)**: Prefer optional backward-compatible params or new helper over breaking caller contracts.
4. **Hidden Breaking Change**: Unrequested DB migration, public API break, auth shift, or >3-dir split requires STOP + 5-line impact/rollback plan.
5. **Opportunistic Ban**: Keep unrelated smells in a read-only note, never in the active diff.
6. **Zombie Layer (`legacy_*`/`v1_*`)**: Verify zero consumers before deleting; unverified consumers stay `HOLD_UNKNOWN`.
7. **2-Failure Spiral**: After 2 failed fix attempts, freeze scope and inspect minimal repro + runtime state (`systematic-debugging`).
8. **Scope-Creep Split**: If unrelated tasks pile onto one branch/session, flag blast-radius risk and provide a paste-ready handoff brief for a clean split.

## Progressive Reference Loading
Load only when executing a multi-module or contract-level refactor (skip for lookups or single-area diagnosis):
| Task Facet | Load Reference |
|---|---|
| Alignment echo-back, risk-tiered review, API/DB/UI/CI impact matrices | `skills/change-impact/references/impact-matrix.md` |
