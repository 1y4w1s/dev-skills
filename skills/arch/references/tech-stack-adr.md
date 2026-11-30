# Tech Stack Selection ADR & NFR / Capacity Baseline

> **Load when**: recording an ADR (`docs/decisions/adr-<nnn>-<slug>.md`), verifying hard-constraint exceptions, or anchoring NFR/SLO capacity baselines (`arch`).
> **Do NOT load when**: writing single-file personal tools with no ADR or capacity baseline needed.

## 1. Decision Discipline (Boring Technology & TCO First)
- Prefer mature, team-familiar technology unless a verified workload or compliance requirement proves it inadequate.
- Evaluate 3-year TCO: build effort, team onboarding, operational overhead, vendor lock-in, and migration/exit cost.
- Default to a **Modular Monolith** before splitting into distributed microservices; justify any network boundary with independent scaling, fault isolation, or organizational ownership needs.

## 2. ADR Required Sections (`docs/decisions/adr-<nnn>-<slug>.md`)
Create an ADR for each primary choice: runtime/framework, primary datastore, auth/IdP & authorization model (RBAC/ABAC/ReBAC), async queue/broker (if any), and deployment topology:
1. **Context & Confirmed Constraints**: Workload, team skills, existing systems, compliance (cite `OQ-xx` for any unconfirmed input).
2. **Decision**: Exact technology/version and scope.
3. **Alternatives Considered**:
   - Standard case: Compare >= 2 realistic rejected alternatives with concrete rejection reasons.
   - **Hard-Constraint Exception**: When a mandatory company platform, existing ERP, or regulatory lock-in leaves only one viable option, state `Single Viable Option — Hard Constraint`, cite the **binding constraint source & approving Owner** (policy doc / contract / sign-off), and document exit/migration cost instead of fabricating strawman alternatives.
4. **Known Drawbacks & Mitigations**: Concrete failure modes, operational limits, and how they are bounded.
5. **Reopen Trigger**: Quantitative threshold that forces revisiting this ADR (e.g., sustained write throughput > 5k TPS or multi-region active-active requirement).

## 3. Enterprise NFR / SLO & Capacity Baseline Table
Anchor architecture choices to verifiable numbers. A row may be marked `Confirmed` **ONLY** when it cites a concrete source & Owner (doc, ticket, benchmark, or stakeholder sign-off); otherwise it MUST cite `OQ-xx`:

| Dimension | Target / Limit | Scope | Status (`Confirmed (Source & Owner)` / `OQ-xx`) | Architecture Implication |
|---|---|---|---|---|
| Throughput (Avg / Peak QPS) | e.g., 50 / 300 QPS | Core write APIs | `OQ-02` | Single primary DB + read replica vs sharding |
| Latency (P95 / P99) | e.g., < 300ms / < 1s | Sync user requests | `Confirmed (Product SLA doc, @lead)` | Sync path avoids slow external ERP calls |
| Data Growth (1-Yr / 3-Yr) | e.g., 200 GB / 1 TB | Transactional store | `OQ-03` | Partitioning & archive retention policy |
| Availability / RTO / RPO | e.g., 99.9% / 30m / 5m | Production service | `Confirmed (Ops Tier-2 policy, @sre)` | Automated PITR backups + restore drill cadence |
| Compliance & Residency | e.g., CN/EU region pin | PII & financial data | `Confirmed (Legal memo #14, @sec)` | Region-locked storage + audit retention |
