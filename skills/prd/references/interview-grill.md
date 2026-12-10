# Adversarial Requirement & Architecture Interview (`interview-grill`)

> **Load when**: starting a greenfield or ambiguous feature/system (`prd` or `arch`), or whenever blocking `OQ-xx` items remain unresolved.
> **Do NOT load when**: executing a well-specified bug fix, localized single-file edit (`router` Fast Path), Q&A, or editing an already-confirmed spec with zero open questions.

## 1. Anti-Premature-Closure Rule (Hard Constraint)
- **Internal quality gates != Owner approval**: Deterministic gates (`doc_gate`, `handoff_gate`, `docs-reviewer` L3c) validate artifact structure and traceability only — they **never** substitute for explicit Owner confirmation (`owner_confirmation` / `OQ-xx` sign-off).
- **Never close early and fabricate**: As long as any blocking business, RBAC, failure, NFR, or stack decision remains unconfirmed, **keep asking** instead of wrapping up prematurely to produce a "complete-looking" draft full of silent assumptions.
- **Explicit exit criteria** — exit the interview loop and start drafting the PRD/ADR **only** when one of two conditions holds:
  1. **Zero blocking unknowns remain**: every decision-shaping branch is answered by the Owner or verified from the codebase/docs; OR
  2. **Explicit Owner deferral**: the Owner directly instructs drafting now with named deferred items — every deferred item MUST stay isolated in `## Open Questions` (`OQ-xx`) as `Accepted-unconfirmed` (never `Confirmed (Source & Owner)`) and MUST NOT lock downstream contracts or invent numeric NFRs.

### 1.1 Async Subagent & Grill-Lock Protocol (Multi-Agent Guardrail)
- **Lock on entry (Opt-In for Blocking Discovery Only)**: Only create `.grill-lock.json` (or `.claude/.grill-lock.json` for Claude Code) (`{"status": "open", "blocking_questions": ["OQ-01: ..."]}`) when running a genuine greenfield/ambiguous `prd` or `arch` interview with unresolved blocking unknowns. **Never** create `.grill-lock.json` for localized edits, Q&A, or when the Owner has already confirmed scope or opted out. 
- While `status == "open"`, `deliver_gate.py hook` (`PreToolUse`, `SubagentStop`, `Stop`) blocks writes to `docs/plans/`, `docs/plan/`, and `.claude/plans/` and flags premature plan output.
- **Subagent completion != exit signal**: Background read-only explorer/research subagents may return while human questions are still pending. A subagent wakeup MUST ONLY cross off repo-verified items or refine remaining `Candidate Default` choices — **never** treat subagent completion as permission to draft or output a plan/PRD/ADR in chat or files.
- **No downstream writer fan-out**: Never dispatch `docs-worker`, `docs-reviewer`, or plan-authoring subagents while the grill lock is `open`.
- **Unlock only on exit**: Update `blocking_questions` as the Owner answers; set `"status": "resolved"` (or `"deferred"` on explicit Owner deferral) with a non-empty `"owner_confirmation"` summary only when §1 exit criteria hold (`deliver_gate.py` blocks self-unlocking without `owner_confirmation`).

## 2. Low-Friction Convergence Protocol (Cut Human Brainstorming Cost)
1. **Look before asking**: Read existing codebase, configs, and docs first — never ask the Owner for facts the repository already proves.
2. **200-word playback + opt-out gate**: Open Turn 1 with a ~200-word playback of the goal, surfacing discovered constraints, conflicts, and cheaper paths. If the Owner did not explicitly ask for deep brainstorming, include a one-line opt-out (*"Or tell me to defer non-blocking items to `OQ-xx` with Candidate Defaults"*).
3. **Walk the decision tree in dependency order (1–3 questions per turn; skip any branch already answered by repo/PRD or N/A to single-user/local tools)**:
   - **Branch 1 (Scope & Non-Goals)**: core user pain, release cut, explicit exclusions (for fuzzy ideas, offer `go` / `needs-clarification` / `kill` recommendation; `kill` is advisory only, decided by Owner).
   - **Branch 2 (Actors, Multi-Tenancy & RBAC)**: roles, tenant isolation, business-key uniqueness, admin/support impersonation.
   - **Branch 3 (States, Failures & External Dependencies)**: core state machine, legacy mapping, negative/concurrency behavior, external ERP/API SoR.
   - **Branch 4 (NFRs & Hard Constraints)**: confirmed QPS/latency/RTO/compliance targets and binding company stack/platform mandates.
4. **Actionable framing per question**: State (a) the exact decision blocked by this question, and (b) a `Candidate Default (Unapproved)` discussion anchor so the Owner can confirm or override rapidly.
5. **Opinionated 2–3 Approaches Gate**: Before writing a full PRD or ADR on a multi-path problem, send one concise comparison of 2–3 concrete routes with trade-offs and a clear recommendation (`Recommended: Option A because ...`).
6. **Post-Draft 3-Pile Triage (`builder-check`, non-blocking items only)**: After drafting (once blocking items are settled per §1), sort remaining minor ambiguities into: (a) *Answered already* in repo/chat, (b) *Minor* (agent proposes `Candidate Default` inside `OQ-xx` as `Accepted-unconfirmed`), and (c) *Theirs* (non-blocking Owner preferences returned in a single final batch).

## 3. Clean Convergence & Zero Chronicle Pollution
- **Direct promotion**: Confirmed answers immediately become `Confirmed (Source & Owner)` rows, `CAP-xx` / `PRD-xx` / `BND-xx` entries, or ADR constraints; accepted defaults stay in `OQ-xx` until explicitly confirmed.
- **Chat vs. file separation**: Keep the Q&A dialogue in chat; persisted PRD/ADR files store only final confirmed rules and explicitly deferred `OQ-xx` — never paste interview transcripts or round-by-round logs into docs.
