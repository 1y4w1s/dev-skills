---
name: docs-audit
description: Read-only repository documentation drift audit combining deterministic checks (`scripts/doc_gate.py`) with bidirectional code-to-doc verification.
---

# docs-audit

## Ownership Boundary
- **Strictly read-only**: Report findings only; never edit code, docs, or git state during an audit.

## Steps
1. Run `python scripts/doc_gate.py check . --lang <lang> --format json` (using `--exclude` for frozen historical archives and `--tracked-only` when auditing CI clean-clone parity) and record all deterministic failures first.
   - **No-Python Fallback**: If `doc_gate.py` is unavailable on the host, run it in a container or perform equivalent static checks: verify `docs/INDEX.md` links resolve, check `source_files` paths exist, and diff volatile counts/flags against canonical code/config.
2. **Active vs. archive boundary**: Separate living current-state docs from frozen historical handoffs/experiments; never audit frozen archives as live contracts, and confirm `docs/INDEX.md` acts strictly as a navigation entrypoint.
3. **Docs -> Code walk**: Verify active leaf docs still match their declared `source_files` and cross-doc volatile counts (routes, tables, default flags) agree with the canonical source.
4. **Code -> Docs walk**: Identify major modules or CLI commands in the repository that have no covering leaf doc in `docs/`.
5. Classify findings by severity (`Wrong`, `Stale`, `Incomplete`, `Cosmetic`) with exact counts per level — never merge `Wrong` and `Cosmetic` into one number.
