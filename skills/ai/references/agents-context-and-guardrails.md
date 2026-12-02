# Context Engineering, Bounded Agent Loops & Guardrails

> **Load when**: designing agent harnesses, context compaction, tool-call ACI, iteration/cost budgets, or credential/HITL boundaries.
> **Do NOT load when**: tuning BM25/RRF retrieval or writing RAGAS CI thresholds.

## 1. Context Engineering & Compaction Safety
- **Attention Budget & Context Rot**: Treat context as a finite O(n^2) resource; avoid lost-in-the-middle degradation by keeping only high-signal tokens and placing critical rules at primacy/recency.
- **Compaction Safety Invariant (OpenClaw Lesson)**: Never store safety, read-only, or suggest-only constraints solely inside compactable chat history. Enforce policy deterministically outside the LLM.
- **Long-Horizon Patterns**: Use external append-only session logs (getEvents()), structured note files (NOTES.md), isolated sub-agents returning 1k-2k token summaries, or just-in-time glob/grep loading.

## 2. Bounded Agent Loops & Tool-Call ACI
- **Hard Bounds & Circuit Breakers**: Every agent loop MUST enforce `max_iterations` / `recursion_limit`, repeated-call circuit breakers (e.g. LoopGuard), and inline token/dollar budget caps (billing dashboards are too late).
- **Tool-Call ACI Design**: Consolidate multi-step REST wrappers into single workflow tools, namespace MCP tools (`service_resource_action`), expose `ResponseFormat` (CONCISE vs DETAILED) with a 25k-token cap, and enforce Poka-Yoke inputs (absolute filepaths).
- **Structured Outputs Only**: Use provider-native Structured Outputs or Pydantic validation (model_validate_json / try-except JSONDecodeError) rather than raw json.loads() on LLM prose.

## 3. Externalized Credentials, Egress & HITL
- **No Credentials in Sandbox**: Store MCP OAuth/API tokens in an external vault accessed via session-scoped proxy so prompt-injected code cannot read them.
- **Deterministic Egress & Off-Account Backups**: Enforce DLP/recipient allowlists at proxy/API gateways (closing Markdown image exfil shifts attacks to CSS/email tools) and isolate backups outside agent-reachable accounts.
- **NeMo Guardrails Streaming Pitfall**: When using stream_async(), set stream_first: false so output rails check chunks before delivery.
