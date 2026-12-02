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
