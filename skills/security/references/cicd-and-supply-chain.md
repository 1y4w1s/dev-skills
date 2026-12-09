# CI/CD, Supply Chain & `L3C-SEC-01..06` Review

Load when authoring or auditing `.github/workflows/*.yml`, `package.json`, Python packaging (`pyproject.toml`/`setup.py`/`.pth`), or performing `L3C-SEC` independent security review.
Do NOT load when only hardening application runtime sinks (SSRF, SQLi, path traversal) or MCP agent code.

## 1. GitHub Actions Hardening (`SEC_GHA_*`)
- **Full 40-Hex SHA Pinning (`SEC_GHA_UNPINNED_ACTION`)**: Pin every external `uses:` to an immutable 40-char commit SHA with a trailing version comment (`actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2`) or `@sha256:...` digest for Docker actions (`tj-actions CVE-2025-30066`, `reviewdog CVE-2025-30154`, `Trivy CVE-2026-33634`). Local `./` paths are exempt.
- **No `pull_request_target` Head Checkout (`SEC_GHA_PR_TARGET_CHECKOUT`)**: Never check out `github.event.pull_request.head.*` or `github.head_ref` inside a `pull_request_target` workflow.
- **No `${{ ... }}` in `run:` (`SEC_GHA_SCRIPT_INJECTION`)**: Never interpolate `${{ github.event.* }}`, `${{ github.head_ref }}`, or `${{ inputs.* }}` directly into `run:`; bind them through `env:` and double-quote `"$VAR"`.
- **Safe `$GITHUB_ENV` / `$GITHUB_PATH` Writes (`SEC_GHA_UNSAFE_ENV_WRITE`)**: Never append unquoted variables or `${{ ... }}` expressions directly to `$GITHUB_ENV` / `$GITHUB_PATH` (`Wazuh GHSA-95w2-gpvr-q4jh`); use random heredoc delimiters.
- **Least-Privilege `permissions:` (`SEC_GHA_BROAD_PERMISSIONS`)**: Declare explicit `permissions:` (default `contents: read`) at workflow or job level; never use `write-all`.
- **No Pipe-to-Shell / Bare-IP Exfil (`SEC_GHA_EXFIL_OR_PIPE_SH`)**: Ban `curl ... | sh` / `wget ... | bash` and outbound posts to bare IPv4 literals or unapproved webhook sinks (`GhostAction`, `wfx-loot`).

## 2. Package & Build Supply Chain (`SEC_SUP_*`)
- **npm CI Hygiene (`SEC_SUP_NPM_UNSAFE_INSTALL`)**: Use `npm ci --ignore-scripts` in CI workflows; audit `package.json` `preinstall`/`install`/`postinstall` hooks for network or shell payloads (`Nx s1ngularity CVE-2025-10894`, `prt-scan`).
- **Python Index & `.pth` Safety (`SEC_SUP_PY_INDEX_OR_PTH`)**: Ban `--extra-index-url` in `pip install` / requirements (dependency confusion); reject `.pth` files executing `import`/`exec`/`eval`/`subprocess` (`LiteLLM PYSEC-2026-2`) and `setup.py` `cmdclass` hooks invoking shell/network calls.

## 3. Independent Security Review (`L3C-SEC-01..06`)
- `L3C-SEC-01`: Trust boundaries & dataflow (all untrusted inputs, SSRF hops, path/symlink/archive boundaries validated).
- `L3C-SEC-02`: AuthN/AuthZ & tenant isolation (fail-closed BOLA/IDOR, OAuth PKCE/redirect allowlist, no `alg: none`).
- `L3C-SEC-03`: Secrets & crypto hygiene (`secrets` CSPRNG, `compare_digest`, zero plaintext secrets in MCP/repo).
- `L3C-SEC-04`: CI/CD & supply chain (40-hex SHAs, minimal `permissions:`, `--ignore-scripts`, no `--extra-index-url`).
- `L3C-SEC-05`: AI/Agent guardrails (untrusted data isolated from instructions, no autonomous IDE/config writes).
- `L3C-SEC-06`: Gate parity & runtime disclosure (`sec_gate.py --strict-unknown` clean; explicitly disclose runtime-only risks not covered statically).
