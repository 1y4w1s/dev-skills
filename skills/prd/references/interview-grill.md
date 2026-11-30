# Adversarial Requirement & Architecture Interview (`interview-grill`)

> **Load when**: starting a greenfield or ambiguous feature/system (`prd` or `arch`), or whenever blocking `OQ-xx` items remain unresolved.
> **Do NOT load when**: executing a well-specified bug fix or editing an already-confirmed spec with zero open questions.

## 1. Anti-Premature-Closure Rule (Hard Constraint)
- **Never close early and fabricate**: As long as any blocking business, RBAC, failure, NFR, or stack decision remains unconfirmed, **keep asking** instead of wrapping up prematurely to produce a "complete-looking" draft full of silent assumptions.
- **Explicit exit criteria** — exit the interview loop and start drafting the PRD/ADR **only** when one of two conditions holds:
  1. **Zero blocking unknowns remain**: every decision-shaping branch is answered by the Owner or verified from the codebase/docs; OR
  2. **Explicit Owner deferral**: the Owner directly instructs drafting now with named deferred items — every deferred item MUST stay isolated in `## Open Questions` (`OQ-xx`) and MUST NOT be silently assumed or locked in downstream contracts.

## 2. Iterative Decision-Tree Protocol
1. **Inspect before asking**: Read existing codebase, configs, and docs first — never ask the Owner for facts the repository already proves.
2. **Walk the decision tree in dependency order**:
   - **Branch 1 (Scope & Non-Goals)**: core user pain, release cut, explicit exclusions.
   - **Branch 2 (Actors, Multi-Tenancy & RBAC)**: roles, tenant isolation, business-key uniqueness, admin/support impersonation.
   - **Branch 3 (States, Failures & External Dependencies)**: core state machine, legacy mapping, negative/concurrency behavior, external ERP/API SoR.
   - **Branch 4 (NFRs & Hard Constraints)**: confirmed QPS/latency/RTO/compliance targets and binding company stack/platform mandates.
3. **Focused rounds (2–4 questions per turn)**: Ask only high-leverage questions that materially change the artifact; never dump 15–20 questions at once.
4. **Actionable framing per question**: State (a) the exact decision blocked by this question, and (b) an optional `Candidate Default (Unapproved)` so the Owner can confirm or override rapidly.
5. **Follow newly opened branches**: If an Owner answer introduces a new edge case or dependency, probe that branch before moving on.

## 3. Clean Convergence & Zero Chronicle Pollution
- **Direct promotion**: Confirmed answers immediately become `Confirmed (Source & Owner)` rows, `CAP-xx` / `PRD-xx` / `BND-xx` entries, or ADR constraints.
- **Chat vs. file separation**: Keep the Q&A dialogue in chat; persisted PRD/ADR files store only final confirmed rules and explicitly deferred `OQ-xx` — never paste interview transcripts or round-by-round logs into docs.
