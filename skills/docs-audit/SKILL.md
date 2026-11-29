---
name: docs-audit
description: Read-only repository documentation drift audit combining deterministic checks (`scripts/doc_gate.py`) with bidirectional code-to-doc verification.
---

# docs-audit

## Ownership Boundary
- **Strictly read-only**: Report findings only; never edit code, docs, or git state during an audit.

## Steps
1. Run `python scripts/doc_gate.py check . --lang <lang> --format json` and record all deterministic failures first.
2. **Docs -> Code walk**: Verify active leaf docs still match their declared `source_files`.
3. **Code -> Docs walk**: Identify major modules or CLI commands in the repository that have no covering leaf doc in `docs/`.
4. Classify findings by severity (`Wrong`, `Stale`, `Incomplete`, `Cosmetic`) with exact counts per level — never merge `Wrong` and `Cosmetic` into one number.
