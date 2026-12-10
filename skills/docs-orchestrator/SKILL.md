---
name: docs-orchestrator
description: Orchestrate multi-agent documentation updates by splitting work into non-overlapping leaf-doc tasks, pre-registering index entries, running `scripts/doc_gate.py`, dispatching independent Reviewers (`Writer != Reviewer`), and logging gate failures with a 2-retry circuit breaker.
---

# docs-orchestrator

## Ownership Boundary
- **Allowed to edit**: `docs/INDEX.md` (plus direct trivial cosmetic fixes under the fast-path rule below, and deleting abandoned new drafts on rollback).
- **Forbidden to edit**: substantive leaf document bodies (owned by `prd`/`arch` for design docs or `docs-worker` for code-grounded docs) and source code.

## Proportionality Fast-Path & Canonical Ownership
- **Opt-In & Scale Gate**: Follow `skills/router/SKILL.md` Operating Guardrails. On repos without `docs/INDEX.md`, or for localized/single-doc edits, do NOT force `docs/INDEX.md` creation, `docs/failures.md` ledgers, `doc_gate.py` blocking, or `Writer != Reviewer` splits.
- **Trivial cosmetic edits** (typo, broken relative link, formatting fix with zero semantic change): Skip multi-agent Writer/Reviewer fan-out; apply directly and run `python scripts/doc_gate.py check . --lang <lang>` (when `docs/INDEX.md` exists).
- **Single-author rule**: PRDs (`docs/plans/<slug>-prd.md`, `doc_type: plan`), ADRs (`docs/decisions/adr-<nnn>-<slug>.md`, `doc_type: decision`), and target system designs (`docs/architecture/<slug>.md`, `doc_type: architecture`) are authored by `prd` / `arch` — never delegate ungrounded business/architecture invention to `docs-worker`.

## Substantive Update Workflow
1. **Scope affected docs**: Run `python scripts/doc_gate.py affected . --changed <files> --format json` (or map new modules/design docs) to get the exact list of leaf docs to create or update.
2. **Pre-register & dispatch Writers**:
   - For any new leaf doc, **pre-register its link in `docs/INDEX.md` before running the gate** (prevents `ORPHAN_DOC` deadlock; if a draft is later abandoned, **delete the abandoned leaf file AND revert its `docs/INDEX.md` line**, then re-run `doc_gate.py check`).
   - Dispatch isolated `docs-worker` subagents for code-grounded docs (or `prd`/`arch` for design docs) with target path, `doc_type`/`status`, `source_files`, `lang`, `docs/anti-patterns/catalog.md`, and `docs/failures.md`.
3. **Run deterministic gate**: After each Writer finishes, run `python scripts/doc_gate.py check . --lang <lang> --format json`.
4. **Gate failure handling (Circuit Breaker = max 2 retries)**:
   - Run `python scripts/doc_gate.py record-failure . --input <report.json>` to deduplicate and log deterministic gate failures in `docs/failures.md`.
   - Bounce exact failing lines back to a fresh Writer run; if the same task fails after 2 retries, stop and escalate to the human owner.
5. **Conditional review exit (`Writer != Reviewer`)**: Once the deterministic gate passes on `Production`/multi-doc/formal `PRD|ADR` governance (or `--review`), dispatch a separate `docs-reviewer` subagent (`L3C-PRD-01..05` / `L3C-ARCH-01..05`). On `Light`/single-doc updates, skip the subagent split and report the diff + `NOT_VERIFIED` boundaries directly.
6. **Final check**: Once both deterministic gate and `docs-reviewer` return `PASS`, finalize `docs/INDEX.md` description if needed, run `python scripts/handoff_gate.py check --prd <prd> --arch <arch> --impl <impl>` when coordinating PRD/Arch/Impl handoffs, and run one final `python scripts/doc_gate.py check . --lang <lang>`.
