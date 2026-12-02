# AI Static Gates, False-Positive Traps & L3C-AI-01..06

> **Load when**: running ai_gate.py, writing custom Semgrep/AST AI rules, or executing L3C-AI-01..06 independent review.
> **Do NOT load when**: tuning chunk sizes or hybrid RRF weights.

## 1. Static Checks & False-Positive Traps
- **Timeouts & Token Caps**: Account for client-level defaults (OpenAI(timeout=30.0)) and reasoning-model parameters (max_completion_tokens on o1/o3/gpt-5*, which reject max_tokens).
- **JSON Parsing**: Do not flag json.loads(llm_resp) when wrapped in try/except (JSONDecodeError, ValidationError) + Pydantic validation, or on strict-schema tool_call.function.arguments.
- **Vector Filters**: Account for single-tenant/public corpora, per-tenant collections, and Postgres RLS before flagging missing filter= kwargs.
- **Bounded Loops**: Exempt while True loops containing explicit break/return/max_iter guards.

## 2. `scripts/ai_gate.py` Honest Static Coverage
- **Enforced Static Invariants**: `AI_CALL_MISSING_TIMEOUT`, `AI_CALL_MISSING_MAX_TOKENS`, `AI_UNBOUNDED_AGENT_LOOP`, `AI_RAW_JSON_LOADS_LLM`, `AI_PROMPT_FSTRING_INJECTION`, `AI_VECTOR_MISSING_FILTER`, `AI_UNPINNED_AI_SDK_DEP`, `AI_DECODE_ERROR`.
- **Not Statically Verifiable**: Cross-file multi-hop taint, runtime indirect prompt injection, silent embedding space drift, and RAGAS faithfulness--verify these during L3C-AI-01..06 review.

## 3. Verifiable `L3C-AI-01..06` Review Protocol (`Writer != Reviewer`)
| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-AI-01` | Skip-RAG & Workflow Discipline | <200k corpus justifies caching vs RAG; workflows exhausted before autonomous loops | Premature RAG/agent loop without cost/complexity justification |
| `L3C-AI-02` | Pre-Retrieval ACL & Embedding Pinning | Tenant/ACL filter inside vector traversal; embedding_model_id+version pinned; blue-green swap | Post-filtering, shared static defaultFilter, or unpinned model swap |
| `L3C-AI-03` | Context & Compaction Safety | Safety/policy enforced outside compactable context; O(n^2) budget & 25k tool cap set | Constraints stored only in chat history subject to compaction |
| `L3C-AI-04` | Bounded Loops, Credentials & HITL | Hard max_iterations + cost cap + externalized credentials + HITL for destructive/egress actions | Unbounded agent loop, sandbox secrets, or unapproved external sends |
| `L3C-AI-05` | Eval & Red-Team Gates | 20-50 golden tasks (pos+neg), deterministic CI checks, RAGAS/DeepEval & red-team probes | Prompt-only tuning with zero regression evals or no negative cases |
| `L3C-AI-06` | Static Gate & Legal/Liability Alignment | ai_gate.py + sec_gate.py PASS; user-facing disclaimers & citation grounding match prd | Missing ai_gate.py pass or ungrounded high-stakes claims |
