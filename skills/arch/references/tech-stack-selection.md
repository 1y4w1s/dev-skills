# Tech-Stack Selection & Anti-Overengineering Guide

> **Load when**: choosing a runtime, framework, datastore, queue, cache, or external service for a new system or major refactor (`arch`), or when evaluating competing tech-stack proposals.
> **Do NOT load when**: writing an ADR where a binding company platform or ERP lock-in already leaves a single viable option (use `tech-stack-adr.md` §2 Hard-Constraint Exception).

## 1. Step 0 Sizing Envelope Gate (Prune Before Comparing)
Confirm or bound the workload envelope **before** comparing distributed technologies:
- **Metrics**: Average / Peak QPS, concurrent active users, 1-yr / 3-yr data growth, team size, and hard SLA/RTO. When workload numbers are `OQ-xx`, assume conservative small-scale defaults, record `OQ-xx`, and defer distributed infra until confirmed.
- **Anti-overengineering cutoff**: If peak write load `< 100 QPS`, 3-yr data `< 100 GB`, single-region, and team `<= 10` engineers, **stop in one paragraph** — default to a **Modular Monolith** + the team's existing mature relational DB (or PostgreSQL / SQLite for `skills/backend/SKILL.md` Tier 1 solo/local tools). Do not generate microservice topologies or distributed-broker ADRs unless a confirmed NFR proves single-node limits are exceeded.

## 2. `Not When` Pattern-Pruning Table
Drop any pattern immediately when its `Not When` condition holds (and prune any option blocked by binding company contracts/ERP lock-in via `tech-stack-adr.md` §2 before scoring):

| Pattern / Tech | Use Only When | `Not When` (Drop Immediately) |
|---|---|---|
| Microservices / Service Mesh | Independent deploy cadence, strict fault/compliance isolation, or multi-team boundary | Team `<= 10` or shared release cycle — use Modular Monolith |
| Kafka / RabbitMQ / Distributed MQ | Cross-service durable event log, >1k msg/s burst buffering, or multi-consumer replay | Single app needing background jobs — use DB-backed job table (`SKIP LOCKED`) |
| Redis Cluster / External Cache | Measured DB read bottleneck or shared cross-instance ephemeral rate-limit/session state | Unmeasured "might be slow" — tune SQL indexes and in-process LRU first |
| Dedicated Vector DB (Pinecone/Milvus) | `> 1M` vectors with filtered ANN SLA or dedicated ML infra team | `<= 1M` chunks on existing Postgres — use `pgvector` + hybrid FTS |
| GraphQL Federation / BFF Mesh | Multiple independent client teams stitching heterogeneous backend subgraphs | Single web/mobile client owned by same team — use typed REST/RPC |

## 3. 5-Step "Name the Built-In First" Filter
Before adding any new core dependency (runtime, framework, datastore, queue, cache, external service), pass all 5 steps in order:
1. **YAGNI**: Is this capability required by a confirmed `CAP-xx` / `PRD-xx` in the current release cut?
2. **Reuse**: Does the repo or company platform already solve this (even imperfectly)?
3. **KISS (Name the Built-In First)**: State explicitly what the language stdlib, framework, or existing DB already provides (e.g., `asyncio`, SQLite FTS5, Postgres `LISTEN/NOTIFY`, stdlib `http.client` vs adding a heavy wrapper).
4. **Operational Simplicity**: Confirm the added dependency does not introduce a separate daemon, schema registry, or upgrade burden disproportionate to its value.
5. **Failure Mode & Reopen Trigger**: Name the #1 production failure mode of the new dependency and the exact metric that triggers revisiting the choice.

## 4. Evidence-Backed Comparison & Tie-Breaker
When >= 2 realistic candidates survive §1–§3, evaluate them across `Fit to NFR`, `3-Yr TCO & Ops`, `Team Familiarity`, and `Ecosystem & Security`:
- **Evidence rule**: Every `0–100` score or `High/Med/Low` rating MUST cite a verifiable fact (benchmark, CVE/release cadence, team skill match, or measured latency). Any claim lacking evidence is `UNSUPPORTED` and cannot justify a winner.
- **Close-Call Tie-Breaker (`TOO_CLOSE`)**: When candidates are within `< 5` points (or qualitatively tied), do **not** force a pseudo-precise winner. Break the tie strictly on (1) existing team fluency and (2) 1-way-door migration/exit cost.

## 5. V0 / V1 / V2 Staged Evolution & Rollback Gate
For every major architectural or tech-stack proposal, structure the recommendation into three explicit stages instead of pitching the endgame upfront:
- **V0 (Minimal Viable under Current Resources)**: Zero new servers and zero non-essential infra; reuse existing stack/DB to validate the core workflow.
- **V1 (Near-Term Growth Optimization)**: Reuse existing stack with targeted indexing, caching, or modular seams; optimize for team maintenance cost.
- **V2 (Scale-Triggered Evolution)**: Distributed or dedicated infra **only** when explicit quantitative upgrade triggers (QPS, P95 latency, storage volume, or team isolation boundary) are met.
- **Mandatory Guard Questions (Answer Before Locking)**:
  1. Under what conditions is **keeping the status quo** better than building V0?
  2. Which real workload metrics does the recommendation depend on (mark missing ones `[UNKNOWN]`)?
  3. What complexity can be safely deferred, and what is the concrete cost of adding it later?
  4. If this choice proves wrong, what is the exact rollback path?
  5. **Hard Floor**: Never cut data correctness, security, or financial/state reliability to save cost.
