---
name: ai
description: AI, RAG, and Agent engineering skill covering skip-RAG thresholds, hybrid retrieval and late chunking, pre-retrieval ACL filtering, blue-green embedding versioning, compaction safety, bounded agent loops, RAGAS/DeepEval CI gates, ai_gate.py, and L3C-AI-01..06.
---

# AI & RAG Engineering Skill (`ai`)

## Ownership & Cross-Domain Boundaries
- **Owns**: Prompt/context engineering, retrieval/chunking, embedding versioning, agent loop/budget/ACI bounds, RAG/agent evals, `scripts/ai_gate.py`, and `L3C-AI-01..06`.
- **Cross-Domain Split**: `prd` owns legal disclaimers/HITL UX; `arch` owns service boundaries; `storage` owns DB provisioning & off-account backups; `security` (`sec_gate.py`) owns generic SQLi/SSRF/secrets/MCP; `testing` owns CI test harnesses.
- **Precedence**: `Policy-from-Reasoning Separation & ACL Isolation > Bounded Loops & Budgets > Grounded Faithfulness > Latency`.

## Mandatory Architecture Decision Gate
- **Skip RAG (< 200k tokens)**: Put the corpus in-prompt with prompt caching unless heterogeneous per-user ACLs, rapid mutation, or high-QPS unit economics require retrieval.
- **Workflows Before Agents**: Exhaust Prompt Chaining, Routing, Parallelization, and Evaluator-Optimizer workflows before introducing autonomous LLM loops.
- **ID-Anchored Entity References**: Resolve entities strictly by canonical ID; never trust or interpolate raw caller-supplied display names into prompts, queries, or tool calls.
- **Multi-Step Context Passthrough**: Audit multi-stage AI chains end-to-end to verify required constraints, locale, and anchor IDs survive every step without silent truncation.
- **Single-Sample Restraint**: never promote a prompt or template change to production from a single-sample A/B win; require a multi-sample eval slice (`>= 5` diverse cases) or keep it as an unshipped experiment.
- **Prompt & Sanitizer Guardrails**:
  - **Few-Shot Recency Bias**: Check trailing few-shot examples so they do not silently override earlier system/user constraints.
  - **Placeholder / Delimiter Injection**: Escape or isolate untrusted user text (`AI_PROMPT_USER_INJECTION_DELIM`) so it cannot spoof system/assistant delimiters or template placeholders.
  - **Sensitive-Word Regex Parity**: Every content-filter/redaction regex MUST have paired positive/negative unit tests covering case-insensitivity and word boundaries.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Hybrid search, chunking, pre-retrieval ACL & embedding versioning | `skills/ai/references/rag-retrieval-and-versioning.md` |
| Context compaction safety, bounded loops, ACI & credentials | `skills/ai/references/agents-context-and-guardrails.md` |
| Golden 20-50 evals, RAGAS/DeepEval, pass@k vs pass^k & Promptfoo | `skills/ai/references/evals-and-ci-gates.md` |
| Static checks, ai_gate.py traps & L3C-AI-01..06 | `skills/ai/references/static-gates-and-review.md` |

## Deterministic Gate & Independent Review
- Run `python scripts/ai_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`).
- Run `L3C-AI-01..06` (`Writer != Reviewer`) on `Production`/explicit `--review` changes; confirm acceptable quality/hallucination thresholds with the Owner and disclose unverified runtime eval variance explicitly.
