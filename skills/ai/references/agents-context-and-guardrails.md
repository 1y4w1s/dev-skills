# Context Engineering, Bounded Agent Loops & Guardrails

> **Load when**: designing agent harnesses, context compaction, tool-call ACI, iteration/cost budgets, or credential/HITL boundaries.
> **Do NOT load when**: tuning BM25/RRF retrieval or writing RAGAS CI thresholds.

## 1. Context Engineering & Compaction Safety
- **Attention Budget & Context Rot**: Treat context as a finite O(n^2) resource; avoid lost-in-the-middle degradation by keeping only high-signal tokens and placing critical rules at primacy/recency.
- **Compaction Safety Invariant (OpenClaw Lesson)**: Never store safety, read-only, or suggest-only constraints solely inside compactable chat history. Enforce policy deterministically outside the LLM.
- **Long-Horizon Patterns**: Use external append-only session logs (getEvents()), structured note files (NOTES.md), isolated sub-agents returning 1k-2k token summaries, or just-in-time glob/grep loading.

## 2. Bounded Agent Loops & Tool-Call ACI
- **Hard Bounds & Circuit Breakers**: Every agent loop MUST enforce `max_iterations` / `recursion_limit`, repeated-call circuit breakers (e.g. LoopGuard), and inline token/dollar budget caps (billing dashboards are too late).
- **Semantic Progress vs. Research Convergence**:
  - Do not borrow `decision-forge` research convergence rules (e.g., "2 rounds with no new evidence") as a hardcoded runtime tool-loop limit, and do not invent unauthorized global call caps.
  - Detect **no-progress runtime loops** by checking whether the *next turn actually receives* new information, whether the target object/cursor changes, and whether the business stage advances—not by HTTP 200 status alone. Keep legitimate pagination and multi-item batch reads green, and validate loop guards with zero-cost mock replay comparing repeated identical inputs against advancing inputs.
- **Tool-Call ACI Design**: Consolidate multi-step REST wrappers into single workflow tools, namespace MCP tools (`service_resource_action`), expose `ResponseFormat` (CONCISE vs DETAILED) with a 25k-token cap, and enforce Poka-Yoke inputs (absolute filepaths).
- **Structured Outputs Only**: Use provider-native Structured Outputs or Pydantic validation (model_validate_json / try-except JSONDecodeError) rather than raw json.loads() on LLM prose.

## 3. Externalized Credentials, Egress & HITL
- **No Credentials in Sandbox**: Store MCP OAuth/API tokens in an external vault accessed via session-scoped proxy so prompt-injected code cannot read them.
- **Code-Level AuthZ for Paid/Irreversible Tools**: Never rely on prompt instructions alone to gate billing, paid generation, or irreversible mutations; enforce an explicit server/code-level authorization flag or token per action so prompt injection cannot trigger unapproved charges.
- **Deterministic Egress & Off-Account Backups**: Enforce DLP/recipient allowlists at proxy/API gateways (closing Markdown image exfil shifts attacks to CSS/email tools) and isolate backups outside agent-reachable accounts.
- **NeMo Guardrails Streaming Pitfall**: When using stream_async(), set stream_first: false so output rails check chunks before delivery.

## 4. Production Harness Discipline (Cache, Bounding, Idempotency & Isolation)
- **Tool-Output Bounding (No Context Bombs)**: Enforce a hard byte/line cap (e.g., 8–16 KB or 200 lines) on every tool result; spill overflow to a scratchpad file and return only head/tail + the file path pointer—never inject unbounded stdout or raw HTML/JSON into `messages`.
- **KV-Cache Prefix Stability**: Keep static system instructions and sorted tool schemas at the prefix; place dynamic timestamps, retrieved memories, and mutable session state at the tail or user turn so prompt caching is never invalidated per step.
- **Tool Tiers, Idempotency & Actionable Errors**: Classify tools as `Read-Only`, `Idempotent-Write`, or `Irreversible-Side-Effect`; attach `idempotency_key` to mutating calls and return structured error codes + recovery hints to the LLM instead of bare `Failed` so loops do not retry identical bad args.
- **Subagent Context Isolation**: Spawn subagents with zero inherited chat noise (context-free brief: exact paths, constraints, output schema), returning bounded structured summaries with file/line evidence.
