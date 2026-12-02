# Containers, Honest Health Probes & Cross-Platform CI Parity

> **Load when**: writing Dockerfiles, Compose/K8s manifests, /healthz vs /readyz endpoints, or Linux/macOS/Windows CI matrices.
> **Do NOT load when**: configuring SemVer tags or Sigstore bundles.

## 1. Container & Orchestration Reproducibility
- **No Mutable Tags**: Never use FROM :latest or untagged images in Dockerfiles, Compose, or K8s manifests (exempt FROM scratch and multi-stage AS aliases).
- **PID-1 Signal Handling**: Always use JSON exec form for CMD and ENTRYPOINT ([\python\, pp.py\]) so SIGTERM reaches the process for graceful shutdown.
- **K8s Readiness & Resources**: Require readinessProbe on Deployments/StatefulSets; set memory requests = limits and CPU requests, while avoiding arbitrary CPU limits that cause CFS throttling.

## 2. Honest /healthz (Liveness) vs /readyz (Readiness)
- **Liveness (/healthz) = Shallow**: Verify only that the process is alive and un-deadlocked. Never probe DBs/APIs in liveness (transient DB blips cause cluster-wide restart storms).
- **Readiness (/readyz) = Deep (with Guardrails)**: Probe required hard dependencies with tight timeouts (e.g. 500ms) and circuit breakers, returning 503 when unready. Keep probe payloads < 10 KiB.

## 3. Cross-Platform CI Matrix Parity (Linux / macOS / Windows)
- **Uniform Shell & Line Endings**: Set shell: bash on cross-OS GitHub Actions steps; enforce LF line endings (.gitattributes) for shell scripts and shebangs.
- **Case Sensitivity**: Catch case-only filename renames (core.ignorecase=true on macOS/Windows vs ext4 Linux) in CI builds before deploy.
- **Full Git History**: Pass fetch-depth: 0 in release/changelog workflows so tag sorting and diff resolution work accurately.
