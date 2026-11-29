---
name: docs-orchestrator
description: Orchestrate multi-agent documentation updates by splitting work into non-overlapping leaf-doc tasks, dispatching isolated Writers, running the deterministic gate (`scripts/doc_gate.py`), dispatching independent Reviewers (Writer != Reviewer), and logging failures with a 2-retry circuit breaker.
---

# docs-orchestrator

## Ownership Boundary
- **Allowed to edit**: `docs/INDEX.md` only.
- **Forbidden to edit**: leaf document bodies (delegated to `docs-worker`) and source code.

## Workflow
1. **Scope affected docs**: Run `python scripts/doc_gate.py affected . --changed <files> --format json` (or map new modules) to get the exact list of leaf docs to create or update.
2. **Dispatch isolated Writers**: Spawn one `docs-worker` subagent per target leaf doc with: target doc path, exact `source_files` to read, target `lang`, `docs/anti-patterns/catalog.md`, and relevant rows from `docs/failures.md`.
3. **Run deterministic gate**: After each Writer finishes, run `python scripts/doc_gate.py check . --lang <lang> --format json`.
4. **Gate failure handling (Circuit Breaker = max 2 retries)**:
   - Run `python scripts/doc_gate.py record-failure . --input <report.json>` to deduplicate and log the failure in `docs/failures.md`.
   - Send the JSON findings back to a fresh `docs-worker` run with the exact lines to fix.
   - If the same task fails after 2 retries, stop immediately and escalate to the human owner with the failure report.
5. **Independent semantic review (Writer != Reviewer)**: Once the deterministic gate passes, dispatch a **separate** `docs-reviewer` subagent (never the same session that wrote the doc) to verify code accuracy, absence of hallucinated features, and global AI readability.
   - If `docs-reviewer` returns `FAIL`, record the failure reason and bounce back to `docs-worker` (sharing the 2-retry budget).
6. **Commit index**: Only after both deterministic gate and independent review return `PASS`, update `docs/INDEX.md` and run one final `python scripts/doc_gate.py check . --lang <lang>`.
