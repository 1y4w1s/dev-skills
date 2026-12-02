# Versioning, Changelog & Supply-Chain Provenance

> **Load when**: bumping SemVer, curating CHANGELOG.md, configuring release-please/semantic-release/goreleaser, or signing artifacts with SLSA/Sigstore.
> **Do NOT load when**: tuning Kubernetes readinessProbes or Argo Rollouts analysis templates.

## 1. SemVer 2.0.0 & Immutability
- **Bare SemVer Only**: Store MAJOR.MINOR.PATCH (no leading zeroes, no v prefix in manifests/tags). Reserve v{version} for human display.
- **Immutable Releases**: Never overwrite a published package or container tag; ship a new version for any fix.
- **Pre-Release & Build Metadata**: Pre-release (-alpha, -rc.1) has lower precedence than normal releases; +build metadata MUST be ignored in precedence comparisons.

## 2. Keep a Changelog (1.1.0 / 2.0.0)
- **Structure**: Maintain [Unreleased] at top, reverse-chronological ISO 8601 (YYYY-MM-DD) dates, [YANKED] for pulled releases, and omit empty subsections.
- **Six Canonical Sections**: Added, Changed, Deprecated, Removed, Fixed, Security. Prefix breaking changes with **Breaking:** and lead Security entries with CVE IDs.
- **Automation Traps**: Default GITHUB_TOKEN in release-please/semantic-release will NOT trigger downstream on: release/tags workflows unless using a GitHub App token or same-workflow publishing.

## 3. SLSA v1.2 Provenance & Sigstore Cosign Bundles
- **Build L2/L3**: Generate signed provenance on a hardened isolated builder with signing keys inaccessible to user build steps; verify externalParameters and builder.id downstream.
- **Sigstore Bundles**: Sign artifacts keyless via OIDC -> Fulcio -> Rekor and distribute .sigstore.json bundles (OCI 1.1 referrers) for offline verification.
- **Revoke Legacy Tokens**: When enabling OIDC Trusted Publishing (PyPI/npm), explicitly revoke all legacy long-lived API tokens (ultralytics lesson).
