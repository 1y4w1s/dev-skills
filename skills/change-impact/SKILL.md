---
name: change-impact
description: Brownfield pre-edit blast-radius workflow for shared helpers, API contracts, database schemas, core configs, and multi-module refactors. Maps callers/consumers, activates required domain skills, and enforces reversibility-gated confirmation.
---

# Change Impact & Blast Radius (`change-impact`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow skill (`Cross-Cutting`). Runs **before** modifying existing shared code, schemas, APIs, or configs. Does not replace domain rules—it maps blast radius and **activates** the exact domain skills (`backend`, `storage`, `frontend`, `security`, `testing`, `release`) required for the change.
- **Bypass**: Skip for read-only lookups or isolated single-file additions that change no shared symbol, contract, or schema.

## Mandatory 3-Step Blast-Radius Protocol
1. **Map Blast Radius (`rg` / AST / `git diff`)**:
   - Search all callers, imports, downstream consumers (UI, jobs, webhooks), data/schema boundaries, and existing tests referencing the target symbol or file.
   - Check serialized/persisted state (DB rows, local config files, cached payloads) that outlives the process.
2. **Activate Required Domain Skills (Multi-Branch Fan-In)**:
   - Explicitly load every domain `SKILL.md` touched by the blast radius instead of editing blind from a single branch (e.g., an API + schema change activates `backend` + `storage` + `testing`).
3. **Reversibility-Gated Action (Two-Way vs. One-Way Door)**:
   - **Reversible internal changes** (updating an internal helper and all in-repo callers/tests with no external contract change): Print the mapped impact list upfront, then proceed safely, update all callers/tests together, and run `deliver_gate`.
   - **Irreversible or contract-breaking changes** (public API fields, DB column drops/renames, auth/billing boundaries, ambiguous business semantics): **STOP** and present the impact evidence + options for Owner confirmation before editing.

## Progressive Reference Loading
| Task Facet | Load Reference |
|---|---|
| API contracts, DB schemas, shared UI components/tokens, global config/CI matrices | `skills/change-impact/references/impact-matrix.md` |
