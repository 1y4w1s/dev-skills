> **Load when**: A task spans >2 domains (full-stack slice, AI/RAG, hotfix, security, desktop IPC, arch split).
> **Do NOT load when**: The task stays cleanly within 1–2 single domains already routed directly by `skills/router/SKILL.md`.

## Cross-Domain Production Clusters (1–2 Full Skills + Guardrails)
Keep the 1–2 full-skill-per-phase cap (including Upper Funnel) to avoid context dilution: in multi-step execution, follow the phase handoffs + inline guardrails below; in single-turn design/review across 3+ domains, load at most 2 primary `SKILL.md` files plus at most 1 targeted `reference` per adjacent domain (never sweep every domain's full `SKILL.md` and references):

| Production Cluster | Phase Handoff Sequence | Inline Non-Negotiable Guardrails |
|---|---|---|
| **Full-Stack Feature Slice** | `prd` -> `storage` + `backend` -> `contract_gate` -> `ux-design` (direction) -> `frontend` (execution) -> `testing` | Lock DB migration idempotency + BOLA authz before building UI; verify API/TS contract parity |
| **AI / RAG Pipeline** | `ai` (+ `security`/`storage` guardrails) -> `frontend` -> `testing` | Enforce tenant/`kb_id` vector filters, prompt-injection boundaries, `max_tokens`/timeouts, and SSE `AbortController` |
| **Production Incident / Hotfix** | `systematic-debugging` -> `backend` / `storage` -> `release` | Minimal repro first; verify DB lock safety, cache invalidation, and rollback path before shipping |
| **Cross-Stack Security Hardening** | `security` -> `backend` / `storage` / `frontend` -> `testing` | Cover input boundary -> DB RLS/ownership -> client token storage -> red-to-green negative test |
| **Desktop / Cross-Process IPC** | `backend` + `frontend` -> `security` -> `release` | Never block UI/main thread on subprocess/network; normalize Windows paths; keep manifest versions synced |
| **Architecture Evolution** | `change-impact` -> `arch` + `legacy-refactor` -> `docs` -> `testing` | Map all callers before moving boundaries; check AST import cycles and update `docs/` |
