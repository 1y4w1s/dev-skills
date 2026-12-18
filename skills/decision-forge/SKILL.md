---
name: decision-forge
description: "Upper-funnel cognitive & decision protocol (manual opt-in): blind option framing before recommendation, non-sycophantic independent critique, stopping criteria, epistemic 4-tag discipline, and reverse-mentor coaching."
---

# Decision Forge & Epistemic Discipline (`decision-forge`)

## Funnel Role & Bypass
- **Role**: Upper-funnel decision & learning workflow (`Cross-Cutting`, manual opt-in). Activate **only** when the user explicitly asks for blind options without a recommendation, independent critique of their decision, explicit stopping criteria, V0/V1/V2 staged tradeoffs, or reverse-mentor coaching.
- **Bypass**: Never auto-trigger on routine coding, single-file edits, or decided implementation tasks.

## Core Protocols (Always Active When Loaded)

### 1. Epistemic 4-Tag Discipline
On every non-trivial technical judgment, separate claims into four explicit buckets:
- **`[FACT]`**: Directly backed by evidence (cite exact file, command, or runtime output).
- **`[INFERENCE]`**: Reasoned from facts (state the premise it depends on).
- **`[RECOMMENDATION]`**: Proposed action and why (omitted during Blind Decision phase).
- **`[UNKNOWN]`**: Unverified, missing, or unmeasured; never erase real uncertainty for false comfort.
- **Hard Bans**: Never cite your own previous turn as independent evidence; never treat report prose or static code presence as verified runtime behavior.

### 2. Stopping Criteria (Define Before Researching)
Before deep investigation, lock five boundaries:
1. What concrete decision does this round support?
2. What minimum evidence is sufficient to make it?
3. Which open questions would **not** change this decision even if studied further?
4. Which findings require pausing and escalating to the Owner?
5. **2-Round Cutoff**: If two consecutive rounds produce no new decision-changing evidence, stop expanding and recommend converging or changing method. Never measure progress by defect/finding count.

### 3. Representative Sample Before Full Rollout
Identify the single uncertainty most likely to cause full rework, and build the lowest-cost **representative sample** covering the real critical seam (not a toy demo) before scaling implementation.

## Progressive Reference Loading (Load Only What This Turn Needs)
| Mode | Load Reference |
|---|---|
| Blind options (no recommendation) → Owner picks → Independent non-sycophantic critique | `skills/decision-forge/references/blind-decision-and-critique.md` |
| Reverse-mentor 7-step coaching loop (build Owner judgment from a real case) | `skills/decision-forge/references/reverse-mentor.md` |
| V0 / V1 / V2 staged architecture & rollback comparison | `skills/arch/references/tech-stack-selection.md` (§5) |
