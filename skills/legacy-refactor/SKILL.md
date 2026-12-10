---
name: legacy-refactor
description: Upper-funnel workflow for untangling legacy spaghetti codebases ("屎山"), god modules, and high-coupling paths. Enforces hotspot mapping, characterization tests before edits, thin-slice strangler extraction, and mandatory deletion of replaced shims.
---

# Legacy Refactor & De-Spaghettification (`legacy-refactor`)

## Funnel Role & Bypass Boundary
- **Role**: Upper-funnel workflow skill (`Cross-Cutting`). Runs **before** refactoring legacy, high-coupling, or under-tested code; pairs with `change-impact` for caller blast radius, activates affected domain skills (`backend`, `storage`, `frontend`, `testing`), and gates increments with `deliver_gate --diff-base`.
- **Bypass**: Skip for greenfield files, trivial localized renames, or isolated bugfixes (`systematic-debugging`).
- **Boundary**: Follow the 7-Scenario Brownfield Decision Gate in `skills/change-impact/SKILL.md`—never mix unrelated opportunistic cleanups or unverified legacy-shim deletions into the active slice.

## Mandatory 4-Step Untangling Protocol
1. **Map Hotspots & Seams First (Read-Only)**:
   - Run `python scripts/hotspot_scan.py check . --top 15` to rank files by `lines × caller fan-in × nesting` and surface zero-caller dead files instead of guessing.
   - Confirm zero-caller dead-code candidates with the Owner if external/dynamic callers cannot be ruled out statically, and locate the narrowest seam (I/O boundary, pure transform, or stable interface).
2. **Lock Behavior Before Splitting (Characterization First)**:
   - Never refactor structure and change business behavior in the same diff.
   - If the target lacks regression coverage, write characterization tests (input → output / snapshot / DB-state assertions) against its **public boundary** and verify green **before** moving code.
3. **Thin-Slice Strangler + Diff-Scoped Gate**:
   - Extract one cohesive unit per slice (avoid fragmenting clear linear flows into tiny 15-line hops just to shrink line counts).
   - Run `deliver_gate --diff-base <ref>` so untouched legacy debt does not block progress while every touched hunk stays clean (`BE_HIGH_COMPLEXITY_OR_DEEP_NESTING` warns on oversized/deeply nested functions).
4. **Mandatory Deletion (Zero Permanent Shims)**:
   - Delete verified-unused branches, dead feature flags, and temporary compatibility re-exports in the same slice (or confirm external callers first)—never leave unapproved parallel implementations behind.

## Progressive Reference Loading
| Task Facet | Load Reference |
|---|---|
| Hotspot ranking, characterization test seams, strangler patterns, avoiding over-splitting | `skills/legacy-refactor/references/strangler-and-char-tests.md` |
