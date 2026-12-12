---
name: change-impact
description: Brownfield pre-edit blast-radius workflow for shared helpers, API contracts, database schemas, core configs, and multi-module refactors. Maps callers/consumers, activates required domain skills, and enforces reversibility-gated confirmation.
---

# Change Impact & Blast Radius (`change-impact`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow (`Cross-Cutting`). Runs **before** editing shared code, schemas, APIs, or configs; maps blast radius and **activates** touched domain skills (`backend`, `storage`, `frontend`, `security`, `testing`, `release`).
- **Bypass**: Skip for read-only lookups or isolated new files changing no shared symbol, contract, or schema.

## Mandatory Pre-Flight & Blast-Radius Protocol
0. **Project-First Anchor & Pre-Flight**:
   - Read repo `AGENTS.md`/`CLAUDE.md`/canonical state map (respecting `.gitignore` and dirty-file ownership) before applying `dev-skills` defaults.
   - Run `python scripts/preflight_probe.py --root . [--url <api_or_health>] [--port <db_or_dev>]` on brownfield apps; exit `2` (`BLOCKED_AUTH`/`UNREACHABLE`) = **STOP** and fix env/auth before writing code; mark `dirty_files` off-limits.
1. **Map Blast Radius (`rg` / AST / `git diff`)**:
   - Search callers, imports, downstream consumers (UI, bridges/proxies, jobs, webhooks), schema boundaries, tests, and persisted state.
   - For brownfield UI refactors, inventory KeepAlive `id` collisions and dual-mounted rail/drawer splits (`ux-design/references/art-direction-and-iteration.md` §4).
   - For deprecations or state-machine changes, bind UI hints + tool semantics + lock whitelists + manual recovery into one checklist so no cross-panel deadlock remains.
2. **Activate Touched Domain Skills**: load every domain `SKILL.md` in the blast radius (e.g., API + schema -> `backend` + `storage` + `testing`).
3. **Reversibility-Gated Action**:
   - **Reversible internal changes** (in-repo callers/tests only): print impact list, update all callers/tests together, close with `deliver_gate`.
   - **Irreversible or contract-breaking** (public API, DB drops/renames, auth/billing, ambiguous semantics): **STOP** and present impact + options for Owner confirmation.

## Brownfield 8-Scenario Decision Gate
1. **God-Function Fix**: add characterization test first, extract only affected slice, leave rest untouched.
2. **3-Patch Breaker**: if >=2 defensive layers already fail, collapse into explicit single-pass states instead of adding a 3rd `if/try`.
3. **Shared Helper (>=2 Callers)**: prefer optional backward-compatible params or new helper over breaking caller contracts.
4. **Hidden Breaking Change**: unrequested DB migration, public API break, auth shift, or >3-dir split requires STOP + 5-line impact/rollback plan.
5. **Opportunistic Ban**: keep unrelated smells in a read-only note, never in the active diff.
6. **Zombie Layer (`legacy_*`/`v1_*`)**: verify zero consumers before deleting; unverified consumers stay `HOLD_UNKNOWN`.
7. **2-Failure Spiral**: after 2 failed fix attempts, freeze scope and switch to minimal repro + runtime state (`systematic-debugging`).
8. **Scope-Creep Split**: if unrelated tasks pile onto one branch/session, flag blast-radius risk and emit a paste-ready handoff brief.

## Progressive Reference Loading
Load only for multi-module or contract-level refactors (skip for lookups/single-area diagnosis):
- `skills/change-impact/references/impact-matrix.md` — alignment echo-back, risk-tiered review, API/DB/UI/CI impact matrices.
