# Release Static Gates, False-Positive Traps & L3C-REL-01..06

> **Load when**: running rel_gate.py, configuring hadolint/actionlint/kube-linter, or executing L3C-REL-01..06 independent review.
> **Do NOT load when**: writing OpenFeature flag evaluation code.

## 1. Static Checks & False-Positive Traps
- **HEALTHCHECK (DL3057) vs K8s**: hadolint disables DL3057 by default because Kubernetes ignores Dockerfile HEALTHCHECK and uses readinessProbe/livenessProbe.
- **K8s CPU Limits Trap**: Do not enforce trivy AVD-KSV-0011 / checkov CKV_K8S_11 CPU limits by default (causes CFS throttling); enforce memory limits and CPU requests.
- **Empty CHANGELOG Subsections**: Keep a Changelog omits empty subsections; do not require Added/Changed/Fixed to all be non-empty under [Unreleased].

## 2. `scripts/rel_gate.py` Honest Static Coverage
- **Enforced Static Invariants**: `REL_DOCKER_LATEST_OR_UNTAGGED`, `REL_DOCKER_SHELL_CMD_ENTRYPOINT`, `REL_COMPOSE_MUTABLE_IMAGE`, `REL_K8S_MISSING_READINESS`, `REL_GHA_SHALLOW_OR_MISSING_TOKEN`, `REL_CHANGELOG_INVALID_FORMAT`, `REL_HARDCODED_READY_OK`, `REL_DECODE_ERROR`.
- **Not Statically Verifiable**: Runtime canary SLO convergence, actual Sigstore/Cosign verification, cross-OS runner execution, and live /readyz DB degradation--verify during L3C-REL-01..06.

## 3. Verifiable `L3C-REL-01..06` Review Protocol (`Writer != Reviewer`)
| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-REL-01` | Versioning, Changelog & Provenance | Bare SemVer, Keep a Changelog valid, SLSA/Sigstore bundle & legacy tokens revoked | v-prefixed manifest/tag, raw git-log dump, or unrevoked legacy API tokens |
| `L3C-REL-02` | Progressive Rollout & Config Rings | Code, dynamic config, and killswitches use staged canary rings + SLI rollback triggers | Big-bang global rollout or uncanaried killswitch/feature-file push |
| `L3C-REL-03` | Rollback & Migration Ordering | Expand-migrate-deploy-contract order; immutable digest/SemVer rollback path verified | Schema-before-code breakage or rollback pointing at :latest |
| `L3C-REL-04` | Container & K8s Readiness | Pinned base images, JSON exec CMD/ENTRYPOINT, K8s readinessProbe & memory limits | :latest images, shell-form PID 1, or missing readinessProbe |
| `L3C-REL-05` | Honest Probes & Cross-OS Parity | Shallow /healthz, deep bounded /readyz (503 on dep failure), LF/case/shell parity | Hardcoded 200 on /readyz or shallow clone breaking release tags |
| `L3C-REL-06` | Static Gate & CI/Post-Deploy Loop | rel_gate.py + deliver_gate.py PASS; post-push CI watch & live functional probe | Missing rel_gate.py pass or healthcheck-only post-deploy check |
