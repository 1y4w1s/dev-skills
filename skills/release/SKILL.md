---
name: release
description: DevOps and release engineering skill covering SemVer 2.0.0, Keep a Changelog, SLSA v1.2 provenance and Sigstore Cosign bundles, Argo Rollouts canary and OpenFeature flags, honest healthz vs readyz probes, cross-platform CI matrix parity, rel_gate.py, and L3C-REL-01..06.
---

# DevOps & Release Skill (`release`)

## Ownership & Cross-Domain Boundaries
- **Owns**: SemVer 2.0.0, Keep a Changelog, SLSA v1.2/Sigstore provenance, progressive delivery (canary/blue-green/flags/rollback), container/K8s release readiness, CI matrix parity, `scripts/rel_gate.py`, and `L3C-REL-01..06`.
- **Cross-Domain Split**: `security` (`sec_gate.py`) owns GHA SHA-pin/permissions/injection and container root/secrets; `storage` owns DB migrations & PITR; `testing` owns CI test suites & synthetic probes; `backend` owns app handler logic.
- **Precedence**: `Immutable Artifacts & Provenance > Staged Canary & Safe Rollback > Honest Readiness > Velocity`.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| SemVer, Keep a Changelog, SLSA v1.2 & Sigstore Cosign bundles | `skills/release/references/versioning-changelog-and-provenance.md` |
| Canarying, DORA 5 metrics, Argo Rollouts, OpenFeature & rollback | `skills/release/references/progressive-delivery-and-rollback.md` |
| Docker/Compose/K8s probes, healthz vs readyz & OS CI matrix parity | `skills/release/references/containers-probes-and-ci-parity.md` |
| Static checks, rel_gate.py traps & L3C-REL-01..06 | `skills/release/references/static-gates-and-review.md` |

## Deterministic Gate & Independent Review
- **Single-Source Deploy & Full-Topology Parity**: keep all production entry deploy scripts merged on `main` (never stranded on stale feature branches), and run a read-only diff across every live entrypoint (web domains, API status/client routes, HTTP/2 SSE limits, desktop hardcoded origins) before cutover.
- **Live Upstream Smoke (Human/L3c ship check)**: before shipping releases touching external model/payment/gateway integrations, run at least 1 real end-to-end smoke check (with Owner approval if paid) or disclose `NOT_VERIFIED` — `rel_gate.py` does not verify live external upstreams.
- **Post-Ship Slow-Variable Watch**: when shipping DB migrations, scheduled cleanup/GC jobs, or large-table queries, list 1–2 concrete post-deploy watch items in the handoff report (e.g., slow-query `EXPLAIN`, 24h/7d GC completion, table growth).
- **Closure Metric Hygiene**: cite test/gate numbers with `report + timestamp + scope` (never mix snapshots) and split closure counts into `fixed / by-design / handed-off` (blank sign-off tables and broken symbol refs are enforced by `handoff_gate.py` / `doc_gate.py`).
- Run `python scripts/rel_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`).
- **No-Python Fallback**: When `rel_gate.py` / `deliver_gate.py` cannot run on the host, execute the gate inside a container or manually verify SemVer, CHANGELOG, probe honesty, and live smoke evidence.
- Run `L3C-REL-01..06` (`Writer != Reviewer`) on `Production`/explicit `--review` releases; report `Verified`/`NOT_VERIFIED` readiness facts (live canary, cross-OS parity) so the Owner makes the final ship decision.
