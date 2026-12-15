---
name: docs-audit
description: Read-only repository documentation drift audit combining deterministic checks (`scripts/doc_gate.py`) with bidirectional code-to-doc verification.
---

# docs-audit

## Ownership Boundary
- **Strictly read-only**: Report findings only; never edit code, docs, or git state during an audit.

## Steps
1. Run `python scripts/doc_gate.py check . --lang <lang> --format json` (using `--exclude` for frozen historical archives and `--tracked-only` when auditing CI clean-clone parity) and record all deterministic failures first.
   - **No-Python Fallback**: If `doc_gate.py` cannot run on the host, execute it in a container or mark the gate `NOT_VERIFIED: no-python` (never use ad-hoc Node/manual checks to report gate `PASS`), then perform static spot-checks (`docs/INDEX.md` links, `source_files` existence, volatile count diffs).
   - **Tool Defect Isolation**: when a gate script has a confirmed bug, log the tool defect separately without altering or fabricating the gate verdict.
2. **Active vs. archive & doc-type boundary**: Separate living current-state docs from frozen archives, and distinguish `Plan` / `Contract` / `Implementation Record` (never treat a plan doc as shipped delivery); confirm `docs/INDEX.md` stays a pure navigation entrypoint.
3. **Docs -> Code walk**: Verify active leaf docs still match their declared `source_files` and cross-doc volatile counts (routes, tables, default flags) agree with the canonical source.
4. **Code -> Docs walk**: Identify major modules or CLI commands in the repository that have no covering leaf doc in `docs/`.
5. Classify findings by severity (`Wrong`, `Stale`, `Incomplete`, `Cosmetic`) with exact counts per level — never merge `Wrong` and `Cosmetic` into one number.
