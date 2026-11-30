---
name: docs-init
description: Initialize a code-grounded, multilingual repository documentation topology (`docs/INDEX.md`, topic folders, anti-patterns catalog, and failure ledger) from the actual codebase.
---

# docs-init

## Goal
Bootstrap a minimal, anti-hallucination documentation tree so a fresh AI session can understand the entire repository by reading `docs/INDEX.md` and `docs/architecture/overview.md`.

## Steps
1. Inspect the repository tree, manifest (`pyproject.toml` / `package.json`), entrypoints, and tests before writing any doc.
2. Confirm the primary doc language (`zh-CN`, `en`, or another locale file in `locales/`).
3. Create only the folders the repo actually needs under `docs/` (`architecture/`, `engineering/`, `guides/`, `decisions/`, `plans/`, `anti-patterns/`).
4. Create `docs/INDEX.md` (pure navigation entrypoint, never a runtime behavior authority — index links + one-line descriptions only, never inlined prose), `docs/anti-patterns/catalog.md`, and `docs/failures.md` (machine-managed doc-gate failure ledger).
   - **Register both `anti-patterns/catalog.md` and `failures.md` in `docs/INDEX.md`** so `doc_gate.py` reports zero `ORPHAN_DOC` findings.
   - For repos with recurring runtime/OS/CI/eval pitfalls, also create `docs/engineering/failure-patterns.md` with standard YAML frontmatter (`doc_type: reference`, `status: active`, `lang`, `source_files`), register it in `docs/INDEX.md`, and group rows by stable failure domain (`Symptom | Root Cause | Permanent Guardrail | Anchor`), never by task ID or date.
5. For mature repos with historical handoffs or experiment archives, keep frozen archives in read-only directories and isolate them via `doc_gate.py --exclude` rather than deleting evidence or mass-rewriting legacy frontmatter.
6. Draft `docs/architecture/overview.md` with YAML frontmatter (`doc_type: architecture`, `status: active`, `lang`, `source_files`) and an explicit "Not Implemented / Out of Scope" section, and register it in `docs/INDEX.md`.
7. Run `python scripts/doc_gate.py check . --lang <lang>` (add `--tracked-only` for CI parity once tracked in git) and confirm exit code 0 before reporting done.
