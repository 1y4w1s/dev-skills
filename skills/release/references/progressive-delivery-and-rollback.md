# Progressive Delivery, Canarying & Safe Rollback

> **Load when**: designing canary/blue-green rollouts, Argo Rollouts analysis, OpenFeature flags, DORA metrics, or rollback/migration ordering.
> **Do NOT load when**: writing Dockerfile rules or SemVer changelog syntax.

## 1. Google SRE Release & Canary Discipline
- **Hermetic & Mainline-First**: Cut release branches from known-good green revisions; never merge release branches back to mainline (cherry-pick fixes forward/back).
- **Config & Killswitch Canarying**: Subject dynamic configs, ML feature files, and emergency killswitches to staged canary rings and schema/bounds checks (avoid CrowdStrike 2024 and Cloudflare 2025 global push outages).
- **Canary Signal Hygiene**: Run 1 canary at a time per service; use <= 12 SLI-aligned metrics (latency/5xx, excluding 4xx); never use before/after time-space comparisons; keep aggregation windows <= canary duration.

## 2. Argo Rollouts, OpenFeature & DORA 5 Metrics
- **Argo Rollouts**: Enforce failureLimit, consecutiveSuccessLimit, and explicit isNaN(result)/isInf(result)/empty-array guards in AnalysisTemplates. Keep scaleDownDelaySeconds >= 30s on Blue-Green for fast rollback.
- **OpenFeature Flags**: Flag evaluation MUST NOT throw or crash; always return default value on error and avoid logging in hot evaluation paths (use hooks).
- **DORA 5-Metric Model**: Track Change Lead Time, Deployment Frequency, Failed Deployment Recovery Time, Change Fail Rate, and Deployment Rework Rate per service (never aggregate across mismatched services).

## 3. Rollback & Schema-Code Ordering
- **Expand -> Migrate -> Deploy -> Contract**: Run additive DB migrations before new code starts; defer destructive drops to a later release so rollback remains safe without data loss.
- **Immutable Rollback Targets**: Never roll back to :latest or mistyped mutable tags; pin immutable SemVer/SHA tags or @sha256: digests.

## 4. Five-State Release Ladder & Composition Effect Gate
- **Five Distinct Release States**: Never conflate an earlier state with a later sign-off:
  1. **Code Present**: Approved change exists in target branch/commit.
  2. **Deployed**: Live running artifact matches the approved build SHA (not a healthy stale build).
  3. **Enabled**: Runtime config/feature flag/routing exposes the entrypoint to the target cohort.
  4. **Completable**: Real dependencies and end-to-end user path execute without hidden mocks or missing assets.
  5. **Acceptable**: Output quality, latency, billing/refund semantics, and failure recovery meet product contract.
  Every handoff or sign-off line must name **as-of timestamp, environment, build SHA, verified path, and unapproved actions** (attach an explicit object to every "PASS").
- **Composition Effect Gate (Anti-Thundering-Herd Recovery)**:
  - Independently green fixes with zero git conflicts (e.g., unblocking a stuck worker queue + fixing a protocol adapter + enabling billing) can compose into a **new business event** (such as flushing backlogged paid jobs or duplicate user notifications).
  - Before enabling or unblocking interacting fixes, classify pending queue items by state (upstream already accepted / result exists / receipt unknown / still authorized / cancelled) and gate release order explicitly.
