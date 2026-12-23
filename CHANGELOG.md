# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **End-to-end business correctness blind canaries & targeted L2 patches (`evals/canaries/e2e-business-correctness/`, `skills/*/references/`)**: Added 20 object-shifted paired blind prompts and isolated rubrics covering intent-to-side-effect consistency, runtime no-progress loops, dispatch-vs-text receipts, human behavior matrices, cross-layer responsibility triage, upstream output gates, error-copy guidance, shared-environment handoffs, dual-ledger cutover writers, and cross-modal fact preservation; closed the two gaps surfaced by blind testing with single-line L2 additions in `testing/references/business-traceability-and-contracts.md` (distinct request/idempotency keys for one accidental double-trigger + explicit rerun control) and `ai/references/agents-context-and-guardrails.md` (separating `decision-forge` research convergence from runtime semantic progress detection).
- **L2 reference hardening without L1 footprint growth (`skills/*/references/`)**: Added same-identity re-entry (`A -> B -> A`), lock-held batch barrier deadlock, and temporary mitigation exit contracts in `rigor-audit/references/counterexample-checklist.md`; five-state release ladder and composition effect gate in `release/references/progressive-delivery-and-rollback.md`; discriminating sample check in `testing/references/test-design-and-anti-cheating.md`; and orthogonal diversity constraints in `decision-forge/references/blind-decision-and-critique.md`.
- **Zero-dependency multi-language lexer & IR dataflow engine (`scripts/lang_lexer.py`, `scripts/code_ir.py`)**: Replaced regex-only comment/string stripping and single-function taint heuristics with a unified lexer and `FileIRSummary` / `analyze_file_dataflow` engine supporting 3-hop intra-file `authz`, `sink`, and `sanitizer` helper propagation.
- **Cross-file `authz_helpers`, `sink_helpers`, & `sanitizer_helpers` summaries (`scripts/repo_index.py`, `CACHE_SCHEMA = 11`)**: Propagated cross-file authz, sink, and sanitizer helper summaries across JS/TS, Go, Rust, and Java into `sec_gate` (`sec_js_scanner.py`, `sec_lang_scanners.py`) to close the `Source -> Cross-file Authz -> Cross-file Sanitizer -> Cross-file Sink` loop, plus sink-probe fast-path pruning in `scripts/code_ir.py`.

### Changed
- **Monolith decomposition across core gates & semantic providers**: Split oversized orchestrators into focused domain modules while preserving CLI/API backward compatibility:
  - `deliver_gate.py` -> `deliver_diff.py`, `deliver_doctor.py`, `deliver_formatters.py`, `deliver_guards.py`, `deliver_hooks.py` (with dedicated `ci_lint` timing phase and isolated external-benchmark `with_ci_lint=False`)
  - `sec_gate.py` -> `sec_constants.py`, `sec_py_helpers.py`, `sec_js_scanner.py`, `sec_lang_scanners.py`, `sec_supply_chain.py`
  - `be_gate.py` -> `be_constants.py`, `be_lang_scanners.py`
  - `ui_gate.py` -> `ui_constants.py`, `ui_css_scanner.py`, `ui_markup_scanner.py` (with `lang_lexer`-backed comment stripping)
  - `semantic_providers.py` -> `semantic_go_inspector.py`, `semantic_ts_provider.py`, `semantic_py_provider.py`

## [0.9.0] - 2026-12-09

### Added
- **Upper-funnel rigor, brownfield Tier 1R & Tier 0–3 visual presets**: Added `skills/rigor-audit/`, Tier 1R brownfield structural-reshape workflow, Tier 0–3 visual presets, Hero-First Cold Gate, and WebGL/WebAudio showcases in `examples/tier3-frontier-model/`.
- **Preflight, SBOM & real-commit benchmarking**: Added `scripts/preflight_probe.py`, CycloneDX 1.5 SBOM generator (`scripts/sbom_gen.py`, with Python 3.10 `tomllib` fallback), `--screenshot` / `--stress` / CLS / dirty-data probes in `scripts/ui_runtime_probe.py`, and `scripts/real_commit_bench.py`.
- **Empirical rule calibration & expanded evaluation**: Expanded `evals/corpus_manifest.json` from `105` to `294` paired TP/FP ground-truth cases (`150` TP, `144` TN), calibrated `103/112` rules in `rules/registry.json`, and expanded `run_bidirectional_metamorphic()` in `scripts/eval_corpus.py` from `12` to `54` checks across `sec_gate`, `be_gate`, and `ui_gate` (Python, TS/TSX, Go).

### Changed
- **Unified SARIF 2.1.0 & fail-closed hooks**: Unified SARIF 2.1.0 emission across gates, hardened `deliver_gate.py` fail-closed hooks and `sec_gate.py` taint analysis, converged SSoT baselines across `skills/`, and added scheduled external OSS regression in `.github/workflows/ci.yml`.

### Fixed
- **External OSS false positives & CI stability**: Tightened Go `_GO_IO_CALL_RE` (`scripts/repo_index.py`) and HTTP response close checks (`scripts/be_gate.py`) for `reflect.StructField.Tag.Get`, fixed JSX ternary & template placeholder false positives in `scripts/sec_gate.py`, exempted cleanup/logged-fallback handlers in `be_gate.py`, fixed `sec_gate` $O(N^2)$ hotspot, and stabilized `ui_runtime_probe.py` scroll-before-click/axe-audit and Tier 3 `--stress` layout.

## [0.8.1] - 2026-12-07

### Added
- **Zero-dependency property-based tests (`tests/test_properties.py`)**: Added deterministic randomized metamorphic invariants for `exclude` equivalence, `ScanContext` vs `DEV_SKILLS_NO_CTX=1` & bilingual rule parity, `ignore_rules`/`fail_on=critical` conservation, and static `.innerHTML`/`new Date(ts)` invariance.
- **Ground-truth eval cases for `0.8.0` rules**: Added `GT-106` through `GT-113` (TP/FP pairs) in `evals/corpus_manifest.json` covering `UI_TW_ESCAPED_CLASS_LITERAL`, `UI_NONDETERMINISTIC_RENDER`, `UI_MICRO_SLOP_BORDER`, and `SEC_CLIENT_BUNDLE_SECRET`, plus regression tests in `tests/test_ui_gate.py` and `tests/test_deliver_gate.py`.

### Changed
- **Shared gate CLI/AST infrastructure (`scripts/gate_common.py`)**: Added `ScanContext.ast_cache` + `parse_python_ast_cached`, `load_locale`, `build_standard_gate_parser`, and `run_standard_gate_main`, migrating `ai_gate.py`, `db_gate.py`, `test_gate.py`, and `rel_gate.py` to eliminate ~360 lines of duplicated CLI/parser boilerplate and raising the Windows `ProcessPoolExecutor` threshold to 1200 files in `be_gate.py` and `sec_gate.py`.
- **Docs, PRD & plan lifecycle sync**: Archived `docs/plans/v2-tiered-engine.md` to `docs/plans/done/v2-tiered-engine.md` (updated `docs/INDEX.md`), updated `docs/plans/v1-deliver-gate-prd.md` (`v0.8.0`, `CAP-03`–`CAP-05`), removed stale `data-non-tabular` reference in `docs/architecture/overview.md`, and documented `ui_runtime_probe.py` `--interact`/`--urls`/`--save`/`--compare` flags in `README.md` and `README.en.md`.

### Fixed
- **Real-repo dogfooding fixes (`deliver_gate.py`, `ui_gate.py`)**: Returned `None` instead of `"HEAD"` in `_resolve_auto_diff_base` when a git repo has no commits yet, propagated `merged_excludes` (`.dev-skills.json` `exclude`) to all underlying gates in `_run_deliver_gate_inner`, exempted `.innerHTML = ""` and static single-line string literals from `UI_DANGEROUS_HTML_SINK`, narrowed `UI_NONDETERMINISTIC_RENDER` to zero-arg `new Date()` outside JS object literals, moved non-blocking `fail_on=critical` gate messages from `failures` to `warnings` (`passed == True` iff `failures == []`), and fixed `tests/test_deliver_gate.py:405` raw-string escape warning.

## [0.8.0] - 2026-12-07

### Added
- **Modern framework & UX micro-slop gates**: Added `UI_TW_ESCAPED_CLASS_LITERAL`, `UI_NONDETERMINISTIC_RENDER`, and `UI_MICRO_SLOP_BORDER` in `scripts/ui_gate.py`, `SEC_CLIENT_BUNDLE_SECRET` in `scripts/sec_gate.py`, and `duplicate_ids` DOM check plus `--interact` / `--save` / `--compare` / `--urls` modes in `scripts/ui_runtime_probe.py` with locale entries in `locales/en.json` and `locales/zh-CN.json` (`111` total declared rules).
- **Cross-stack & brownfield skill guidance**: Added framework mock-drift, Tailwind v4 literal class scanning, micro-slop border/frame restraint, brownfield UI pre-mount/Keep-Alive/ID-collision contracts, and computed-style/pixel-sampling visual verification across `skills/frontend/`, `skills/ux-design/`, `skills/change-impact/`, `skills/systematic-debugging/`, and `skills/router/`.

### Changed
- **Runtime probe & test gate precision**: Relaxed `prefers-reduced-motion: reduce` in `scripts/ui_runtime_probe.py` to allow `<=200ms` non-layout color/opacity transitions, removed `data-non-tabular` and enforced `.ui-waivers.json` for `data-compact-target`, listed all 5 viewport names in PASS reports, expanded `scripts/test_gate.py` for Cypress/Go/Rust sleep and test paths while downgrading `TEST_OVERMOCKED_CORE` to a non-blocking warning, and raised `git status` timeout to 25s in `scripts/deliver_gate.py`.

### Fixed
- **Gate false negatives, false positives & CLI deadlocks**: Fixed `deliver_gate.py --require-runtime --html` URL handling (`type=str`), `.ts/.js/.mjs/.mts/.cjs` UI scanning parity, `ignore_rules` failure pruning, and `PARTIAL_PASS` wording; removed `gate-ignore` suppressions from `examples/ui-slop-before/index.html` (excluded in `.github/workflows/ci.yml`); fixed gradient contrast `UNKNOWN` forcing, icon-button `alt`/`aria-label`/`title` detection, `overflow-x-auto` / `rel="noreferrer"` / sanitized `dangerouslySetInnerHTML` false positives, local `node_modules/.bin` resolution in `scripts/l3b_runner.py`, barrel re-exports in `scripts/hotspot_scan.py`, and `--profile ux` body matching in `scripts/doc_gate.py`.

## [0.7.0] - 2026-12-07

### Added
- **Schema-level contract drift (CONTRACT_SCHEMA_FIELD_DRIFT)**: Added OpenAPI component schema vs. TypeScript interface/type field-level drift detection in scripts/contract_gate.py with locale entries in locales/en.json and locales/zh-CN.json.
- **Hardened CLI & Action controls**: Added --no-baseline and --asgi-app flags to scripts/deliver_gate.py, heavy/strict-semantic/no-suppress/no-baseline inputs to action.yml, and SECURITY.md disclosure policy.
- **Post-fix test verification & rollback**: Added verify_tests / test_cmd rollback support in scripts/verified_autofix.py.
- **CI truthfulness & packaging**: Added MANIFEST.in + skills/__init__.py so skills/ ships in wheels, and added macos-latest, actionlint + zero-skip l3b_runner, blocking eval_corpus, and package-and-action (pip wheel + uses: ./) to .github/workflows/ci.yml.

### Changed
- **Semantic provider wiring & evaluation rigor**: Switched scripts/deliver_gate.py and run_semantic_providers to run_all_semantic_providers, updated run_ts_semantic_provider engine metadata to ts_heuristic_4hop, upgraded scripts/eval_corpus.py to strict issubset matching with extra-FP counting, 95% Clopper-Pearson intervals, and PIN_ERROR on unpinned external commits, and pinned all 13 external_repos in evals/corpus_manifest.json to real 40-char GitHub commit SHAs.
- **SARIF 2.1.0 & atomic persistence**: Added helpUri, properties.security-severity, and partialFingerprints to SARIF output in scripts/deliver_gate.py, and atomic .tmp + os.replace writes in scripts/gate_common.py and scripts/deliver_daemon.py.

### Fixed
- **Trust boundaries & anti-tamper**: Replaced in-process exec_module ASGI auto-discovery in scripts/heavy_sandbox.py with explicit --asgi-app isolated subprocess execution; added public_paths and 404 handling to run_bola_asgi_probe; added gate-ignore to diff anti-cheat, --no-suppress enforcement on ignore_rules, and expanded hook tamper protection in scripts/deliver_gate.py; quoted sys.executable and script paths in scripts/install_skills.py.
- **Daemon security & semantic precision**: Added X-Dev-Skills-Token auth, 1 MiB body limit, workspace root boundary check, /health version restart, bounded cache, and full CLI/cache-key parity in scripts/deliver_daemon.py; eliminated Go constant SQL variable false positives (collectGoConstVars) and added Python Depends/with/async with/self.* taint tracking in scripts/semantic_providers.py.

## [0.6.1] - 2026-12-07

### Added
- **Multi-language cross-file taint parity**: Added 4-hop cross-file Go inter-procedural taint in `scripts/semantic_providers.py` (`_GO_TYPES_INSPECTOR_SRC`) and TS/JS inter-procedural taint (`_scan_ts_interprocedural_taint`, `run_ts_semantic_provider`).
- **Daemon `/callers` and background lazy-launch**: Added `POST /callers` (in-memory `RepoIndex` cache lookup) and `ensure_daemon_background` in `scripts/deliver_daemon.py`, wired into `PreToolUse` in `scripts/deliver_gate.py`.
- **Heavy-sandbox ASGI auto-discovery**: Added `_discover_asgi_app` in `scripts/heavy_sandbox.py` so `run_heavy_sandbox()` automatically runs `run_bola_asgi_probe` and `run_openapi_contract_probe` when FastAPI/ASGI apps are present.
- **Ground-truth evaluation benchmark**: Added 105-case `ground_truth_cases` (`precision=100.00%`, `recall=100.00%`) in `evals/corpus_manifest.json` and `run_ground_truth_eval` in `scripts/eval_corpus.py`.

## [0.6.0] - 2026-12-06

### Added
- **Multi-language & semantic providers**: Added Go, Rust, and Java/Spring indexing in `scripts/repo_index.py`, AST mutation support in `scripts/mutation_probe.py`, and optional semantic providers (`go/types`, `tsc`, `pyright`, plus `symtable` closure-taint fallback) in `scripts/semantic_providers.py` (`ADR-002`).
- **Incremental localhost daemon & runtime probes**: Added `scripts/deliver_daemon.py` (`http.client.HTTPConnection` localhost IPC) wired into `scripts/deliver_gate.py` (`serve --port`, `--daemon-port`, `DEV_SKILLS_DAEMON_PORT`), `scripts/runtime_sql_probe.py` for runtime SQL N+1 detection, and `scripts/verified_autofix.py` (`deliver_gate.py --fix`) with PostgreSQL version-aware DDL lock modeling in `scripts/db_gate.py`.
- **Corpus & metamorphic evaluation suite**: Added `evals/corpus_manifest.json` and `scripts/eval_corpus.py` covering 600+ wild negative samples, time-sliced CVEs, bidirectional metamorphic tests, and parallelized external OSS repo benchmarks (`ThreadPoolExecutor`), plus `deliver-gate init --refresh`.

### Changed
- **Shared `ScanContext` & Stop-hook ergonomics**: Added `ScanContext` in `scripts/gate_common.py` to deduplicate file walks and `RepoIndex` builds across gates (`DEV_SKILLS_NO_CTX=1` fallback), enabled lazy gate imports and Stop `--diff-base auto` in `scripts/deliver_gate.py`, and linearized URL sanitizer checks in `scripts/sec_gate.py`.

### Fixed
- **Cross-language gate precision & CI hardening**: Hardened Go/Rust/Java comment stripping and non-prod directory exclusions in `be_gate.py`, `sec_gate.py`, and `test_gate.py`, calmed `rel_gate.py` monorepo changelog noise, and expanded `sec_gate.py` `_collect_ip_helpers` for inter-procedural IP/SSRF checks.

## [0.5.3] - 2026-12-05

### Added
- **One-command project onboarding (`deliver-gate init`)**: Auto-detects `.claude`, `.codex`, and `.cursor` hosts, writes `.dev-skills.json` (`profile: auto`, `diff_base: auto`, `fail_on: critical`, `stop_tests: true`), and seals existing findings into `.dev-skills-baseline.json`.
- **Cross-domain & brownfield orchestration**: Added 6 cross-domain production clusters (`skills/router/references/cross-domain-clusters.md`), a 7-scenario brownfield decision gate (`skills/change-impact/`, `skills/legacy-refactor/`), scale/context adaptation in `skills/ux-design/SKILL.md`, and sharper `PreToolUse` `CHANGE_IMPACT_HINT` guidance.
- **Per-domain ablation scorecard**: Expanded `scripts/ablation_bench.py` to 40 cases across 9 gates with per-domain recall/precision reporting.

### Fixed
- **Diff baseline & CI parity**: Fixed `_scan_diff_gate` baseline root-name mismatch, restored `ui_gate.py` `UI_UNSAFE_NOWRAP` handling for `text-overflow` without clipping, kept `skills/router/SKILL.md` within its character budget, and aligned `README.md` / `README.en.md` SSoT counts.

## [0.5.2] - 2026-12-05

### Added
- **GitHub Marketplace readiness**: Added `branding` (`shield` / `blue`) and updated `profile` input description (`auto`, `lite`, `standard`, `strict`) in `action.yml`.

### Fixed
- **Cross-stack false-positive reductions**: Required exact-case `docs/INDEX.md` for `doc_gate` opt-in (avoiding MkDocs/VitePress `docs/index.md` collisions), scoped `--diff-base` migration replay to migration/SQL diffs, improved JS/TS Vitest assertion parsing (`_balanced_js_paren`, generic `expectTypeOf<T>()`), and exempted test files from JS/TS BOLA route checks.

## [0.5.1] - 2026-12-05

### Added
- **Adaptive project-scale profiles**: Added `--profile lite` and `--profile auto` to `scripts/deliver_gate.py` so small/local repositories (<40 code files without CI workflows or `docs/INDEX.md`) run core safety and code gates without ceremony overhead (`doc_gate`, `rel_gate`, `contract_gate`, `test_gate`, `ai_gate`).

### Changed
- **Scoped `--diff-base` execution**: `deliver_gate.py --diff-base` now builds `repo_index` only when code files changed, triggers `contract_gate` only on contract-relevant diffs, and avoids inflating `scanned_files` with full-repo `contract_gate` counts.

### Fixed
- **JS/TS `sec_gate` precision**: Exempted test files (`tests/`, `*.test.*`, `*.spec.*`) from dynamic `new Function`/`eval` alerts and skipped server-side SSRF `fetch()` unknowns in browser/renderer client modules (`scripts/sec_gate.py`).

## [0.5.0] - 2026-12-05

### Added
- **Four-tier engine & heavy sandbox verification**: Added `scripts/repo_index.py` (Python AST + JS/TS symbol, call-graph, `authz_helpers`, and `io_helpers` cache with 7-day TTL pruning), `scripts/heavy_sandbox.py` (copytree diff AST mutation probe, PostgreSQL 16 DSN/Docker/SQLite migration replay, and FastAPI `/readyz` ASGI fault probe), `scripts/ablation_bench.py`, and `scripts/heldout_bench.py`.
- **Tier 1 pro-engine & browser integration**: Added `rules/semgrep.yml` (21 aligned `SEC_*` taint rules), `axe-core` WCAG injection in `scripts/ui_runtime_probe.py`, `allow-skipped-engines` input in `action.yml`, and dedicated `postgres-replay`, `browser-probe`, and `tier1-pro-engines` CI jobs.

### Changed
- **Fail-closed defaults & observability**: `l3b_runner.py` and `deliver_gate.py --tier full` / `--fail-on critical` now fail closed when runtimes or `rules/semgrep.yml` are missing unless `--allow-skipped-engines` is passed; `PARTIAL_PASS` and `skipped_engines` propagate across text, JSON, Markdown summary, and SARIF `invocations` (`executionSuccessful: true`), with platform install hints for skipped binaries.
- **Packaging & hook resilience**: Included `rules*` and `locales*` package data in `pyproject.toml`, added Hook global watchdog budget (`DEV_SKILLS_HOOK_TIMEOUT_SEC`, `DEV_SKILLS_HOOK_FAIL_CLOSED`) and atomic state writes (`_save_json_dict`), and ran Windows CI negative controls under `shell: bash`.

### Fixed
- **Diff-mode path & rule accuracy**: Fixed `--diff-base` subdirectory `--show-prefix` stripping (including dot-prefixed `.config`/`.github`), non-ASCII & POSIX raw-byte path decoding (`-c core.quotePath=false` + `_unquote_git_path`), line-level `unknowns` filtering, JSON early-return `unknowns` parity, SQL comment/quoted/dollar-quoted/`E'...'` scanning, DAO `.get()` & multiline TS taint detection, and `docs/research/external-benchmark-v05.md` attribution.

## [0.4.0] - 2026-12-03

### Added
- **Team & cross-host hardening (v0.7)**: Added `--fail-on {all,critical}`, `.dev-skills.json` repo config, `gate-ignore` `expires=YYYY-MM-DD`, portable `uvx` hooks (`--portable`), per-session `.claude/grill-locks/<digest>.json` with `scope_paths`, `CODEOWNERS` `owners_summary`, and Codex `.codex/hooks.json` + Cursor `.cursor/hooks.json` deterministic hooks (`--write-hooks`).
- **Anti-laziness & interview-grill guards**: Added `SECRET_READ_BLOCKED`, `CLAIM_WITHOUT_EVIDENCE`, `GRILL_LOCK_TAMPER`, `DIFF_ANTI_CHEAT_TEST_WEAKEN`, `BASH_OBFUSCATED_EXEC`, `SubagentStop` hook wiring, `.claude/.grill-lock.json` enforcement, and `deliver-gate` console script alias.

### Changed
- **Cross-file contract context & AST performance**: Preserved full-repo `contract_gate` scan in `--diff-base` mode, parallelized large Python AST scans in `sec_gate.py` via `ProcessPoolExecutor`, trimmed high-footprint `SKILL.md` files, and archived `v0.7` plan under `docs/plans/done/`.

### Fixed
- **12-repo OSS benchmark false-positive hardening**: Exempted MySQL/SQLite dialects in `db_gate.py`, Go `*_test.go` / dotted Node `assert.*` in `test_gate.py`, `pull_request_target` fork guards & Kysely `.execute(async ...)` in `sec_gate.py`, test-fixture secret fallbacks & `NoneType` crash in `be_gate.py`, and Conventional/Covector changelog headings in `rel_gate.py`.

## [0.3.0] - 2026-12-03

### Added
- **Cross-domain business correctness contract**: Added `INV-xx` Business Invariants, State, Permission & Money Matrix + Cross-Role Sign-off to `skills/prd/` and `scripts/doc_gate.py --profile prd`; implemented semantic `INV-xx` boundary-assertion reconciliation and `HANDOFF_SIGNOFF_BLOCKED` in `scripts/handoff_gate.py`, wired into `scripts/deliver_gate.py` and `EVAL-35`.
- **Upper-funnel legacy refactoring & hotspot analysis**: Added `scripts/hotspot_scan.py` and `skills/legacy-refactor/`, plus `BE_HIGH_COMPLEXITY_OR_DEEP_NESTING` (Python/JS/TS/Go/Rust), `BE_COMMENTED_DEAD_CODE`, `UI_GIANT_COMPONENT_OR_MIXED_CONCERNS` (TSX/JSX/Vue), `CONTRACT_ARCH_BOUNDARY_VIOLATION`, `DIFF_BLOAT_WARNING`, and `EVAL-32..34`.
- **Deep skill tech-debt doctor (`scripts/install_skills.py --doctor`)**: Added AST-based CLI flag validation, cross-skill duplicate rule detection, and per-skill char/token footprint ranking.
- **`v0.6` external adoption**: Added `deliver_gate.py --diff-base <ref>`, SARIF 2.1.0 output (`--format sarif`, `--sarif-out`), composite `action.yml`, and `pyproject.toml` CLI entry points.
- `v0.5` cross-layer contract & lifecycle hardening (`CAP-19..23`): `contract_gate.py` (`CONTRACT_ENV_UNDECLARED`, `CONTRACT_API_PATH_MISMATCH`, `CONTRACT_DECODE_ERROR`), diff-bound `Stop` associated pytest gate (`DEV_SKILLS_STOP_TESTS=1`), non-empty SQLite upgrade migration replay in `l3b_runner.py`, Go/Rust native checks in `be_gate.py` (`BE_GO_UNHANDLED_ERR_OR_GOROUTINE`, `BE_RUST_UNWRAP_IN_PROD`), `SessionStart`/`UserPromptSubmit` compact invariant recovery & `CONCURRENT_SESSION_WARNING` in `deliver_gate.py` + `install_skills.py` (92 declared rules).
- `v0.4` production & harness hardening: `deliver_gate.py` `PreToolUse > Bash` guard (destructive DB/infra/git commands, unbound/out-of-scope `rm -rf`, `.env` stdout leak, `DEV_SKILLS_PKG_CHECK=1` slopsquatting 404 block) + cross-turn `DOOM_LOOP_DETECTED` circuit breaker; `sec_gate.py` Unicode Tag/Bidi/offscreen comment scan across `CLAUDE.md`/`AGENTS.md`/`.cursorrules`; `be_gate.py` `BE_FOREACH_ASYNC`; `rel_gate.py` `REL_LOCKFILE_OUT_OF_SYNC`; `install_skills.py --host all` (87 declared rules).
- `deliver_gate.py` `PostToolUse` 2-failure `STOP_LOSS_TRIGGERED` state machine (`P0-1`) and `PreToolUse` high-blast `CHANGE_IMPACT_HINT` non-blocking context injection (`P0-2`), with regression tests in `tests/test_deliver_gate.py`.
- `sec_gate.py` `SEC_SKILL_INJECTION_OR_EXFIL` rule auditing `SKILL.md` and `skills/**/*.md` for prompt injection, hidden control chars, pipe-to-shell, and credential exfiltration (`P1-2`), plus bilingual locale entries (`locales/{en,zh-CN}.json`) and `tests/test_sec_gate.py`.
- `l3b_runner.py` non-Python Tier 1 adapters (`tsc --noEmit`, `golangci-lint run`, `cargo clippy`) (`P1-1`) and `scripts/install_skills.py` cross-host skill sync with `sec_gate` pre-audit (`P1-3`).
- `docs/plans/done/v0.3-tier1-roadmap.md` indexed in `docs/INDEX.md` and `skills/router/SKILL.md` tightened to 51 lines / 4752 chars.
- Upper-funnel cross-cutting workflows (`skills/systematic-debugging/`, `skills/change-impact/`), `skills/router/SKILL.md` pre-domain triage table, routing collision/funnel tests in `tests/test_routing.py`, and brownfield `EVAL-27..28` in `evals/tasks.json`.

### Changed
- Scoped `deliver_gate.py --diff-base` to skip full-repo `doc_gate`/`contract_gate` walks and prune untracked scratch/vendored dirs (9,500+ file external repo `--diff-base HEAD` reduced from `>10s` to `1.09s`), deduplicated `skills/arch/SKILL.md` precedence line, and archived `v0.3..v0.6` plans under `docs/plans/done/`.

## [0.2.0] - 2026-12-02

### Added
- **Tier 1 `scripts/l3b_runner.py` & `deliver_gate.py --tier {fast,full}`**: Pluggable L3b adapters (`semgrep`, `squawk`, `zizmor`, `actionlint`, `hadolint` with explicit `SKIPPED_MISSING_RUNTIME` / exit `3` under `--require-runtime`) plus zero-dep SQLite migration upgrade replay and `/readyz` HTTP fault-injection probes (`tests/test_l3b_runner.py`).
- **Domain `#10` DevOps & Release (`release`)** (`skills/release/SKILL.md` + 4 deep-water references covering SemVer 2.0.0, Keep a Changelog, SLSA v1.2/Sigstore provenance, Argo Rollouts canarying, OpenFeature flags, honest `/healthz` vs `/readyz` probes, cross-OS CI matrix parity, and `L3C-REL-01..06`).
- `scripts/rel_gate.py` zero-dependency DevOps & release static gate with 8 bilingual rules (`locales/{en,zh-CN}.json` total 81 declared rules), `deliver_gate.py` integration, `tests/test_rel_gate.py`, 27-case table-driven routing suite in `tests/routing_cases.json`, and `EVAL-25`..`EVAL-26` (26 eval tasks across 11 active domains).
- **Domain `#7` AI / RAG Engineering (`ai`)** (`skills/ai/SKILL.md` + 4 deep-water references covering skip-RAG thresholds, hybrid search & contextual retrieval, pre-retrieval ACL filtering, blue-green embedding versioning, compaction safety, bounded loops, RAGAS/DeepEval CI gates, and `L3C-AI-01..06`).
- `scripts/ai_gate.py` zero-dependency Python AST & JS/TS AI/RAG safety gate with 8 bilingual rules (`locales/{en,zh-CN}.json` total 73 declared rules), `deliver_gate.py` integration, `tests/test_ai_gate.py`, and `EVAL-23`..`EVAL-24` (24 eval tasks across 10 active domains).
- **Domain `#9` QA & Testing (`testing`)** (`skills/testing/SKILL.md` + 4 deep-water references covering cross-domain business traceability, AI anti-cheating isolation, diff-scoped mutation testing, stateful PBT/DST/chaos, hermeticity, and `L3C-TEST-01..06`).
- `scripts/test_gate.py` zero-dependency Python AST & JS/TS test-quality/anti-cheating gate with 8 bilingual rules (`locales/{en,zh-CN}.json` total 65 declared rules), `deliver_gate.py` integration, `tests/test_test_gate.py`, and `EVAL-21`..`EVAL-22` (22 eval tasks across 9 active domains).
- Domain `#6 Database & Storage` (`skills/storage/SKILL.md` + 4 lifecycle references, zero-dependency `scripts/db_gate.py` with 8 bilingual SQL/migration rules, `deliver_gate.py` integration, `tests/test_db_gate.py`, and `EVAL-19..20`).
- 4-wave global gate & eval hardening: `walk_files_pruned` across gates, fail-closed `--write-baseline` & `load_baseline` validation, `BE_N_PLUS_ONE_LOOP_IO` + JS/Python scope fixes in `be_gate.py`, `@keyframes`/CSS-unescape/`mt-(--gap)`/variant-scoped `duration-0`/JSX-Vue parser fixes in `ui_gate.py`, 320px + Shadow DOM + compact-gap + `UNKNOWN` contrast handling in `ui_runtime_probe.py`, anti-stub & Python `ast.parse` checks in `evals/run_eval.py`, and full `security`/`docs-*` routing test coverage.
- Cross-file Python SSRF session-factory & verified-sanitizer index (with 1-hop derived host tracking and ambiguity pruning), `--profile {strict,standard}` warning tier in `sec_gate.py`, header-verified generated-file warning downgrade, and PEP-758 multi-exception AST fallback in `gate_common.py`.
- Shared `--baseline`, `--write-baseline`, and inline `gate-ignore: <RULE_ID>` suppression across `doc_gate.py`, `ui_gate.py`, `be_gate.py`, and `sec_gate.py` via `scripts/gate_common.py`.
- 26-case table-driven routing suite (including adversarial `planned`-domain refusal cases) in `tests/routing_cases.json` and `tests/test_routing.py` parsing `skills/router/SKILL.md` directly.
- Domain `#8 Security & AppSec` (`skills/security/SKILL.md` + 3 references), zero-dependency `scripts/sec_gate.py` (17 bilingual rules across CI/CD, supply chain, MCP/AI, and AppSec boundaries), `deliver_gate.py` + CI integration, `tests/test_sec_gate.py`, and adversarial `EVAL-16..18`.
- Wired `ui_runtime_probe` (with element-level `nowrap_audit`), no-op `INCOMPLETE` detection, `--blind`/`answer_key.json`, `--out`, strict `UNKNOWN` default, and `EVAL-13`/`EVAL-14` into `evals/run_eval.py` and `evals/tasks.json`.
- Hardened `doc_gate` (`ORPHAN_DOC` directory bypass + `prd`/`adr` profile `doc_type` check), `ui_gate` (`UI_DIV_CLICK_NO_SEMANTICS` keyboard handler), `be_gate` (`BE_HTTP_UNLISTED_CLIENT` incl. `self.session`/`urlopen`), and `handoff_gate` (structured `OQ` status tokens + zero-CAP `UNKNOWN`).
- Unified `scripts/deliver_gate.py` (`check` and `hook` modes), `BND-01` dogfood PRD/ADR (`docs/plans/v1-deliver-gate-prd.md`, `docs/decisions/001-zero-dep-gates.md`), `EVAL-15` multi-file handoff task, TSX/JSX/Vue `--doctrine` in `ui_gate.py`, and JS/TS `fetch`/`catch` checks in `be_gate.py`.
- MIT `LICENSE`, `.claude-plugin/plugin.json` manifest, and `CHANGELOG.md` for standardized skill distribution.

### Changed
- Aligned `skills/router/SKILL.md` frontmatter `name` to `router` to match its parent directory per the Agent Skills specification.
- Replaced the unbacked >=80% mutation-kill requirement in `skills/frontend/references/testing-and-gates.md` with executable canary negative fixtures (consistent with ADR-001 zero-third-party-dependency policy, avoiding external mutation frameworks such as Stryker/mutmut).
- Added `data-non-tabular` cell/ancestor exemption, `networkidle`/rAF stability wait, and Porter-Duff alpha compositing (`resolveBg` and translucent `fg`) in `scripts/ui_runtime_probe.py`.

### Fixed
- Exempted in-process `ASGITransport`, `WSGITransport`, `MockTransport`, and `app=` HTTP clients from `BE_HTTP_MISSING_TIMEOUT` in `scripts/be_gate.py` and aligned `SKIP_DIRS` with `ui_gate.py`.

## [0.1.0] - 2026-11-30

### Added
- 6 active engineering domain skills (`prd`, `ux-design`, `arch`, `frontend`, `backend`, `docs-*`) plus master `router` covering the 11-domain roadmap.
- Zero-dependency deterministic quality gates (`doc_gate.py`, `ui_gate.py`, `be_gate.py`) with 31 bilingual (`zh-CN` / `en`) rules and optional Playwright Chromium probe (`ui_runtime_probe.py`).
