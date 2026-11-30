# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Shared `--baseline`, `--write-baseline`, and inline `gate-ignore: <RULE_ID>` suppression across `doc_gate.py`, `ui_gate.py`, and `be_gate.py` via `scripts/gate_common.py`.
- 20-case table-driven routing suite in `tests/routing_cases.json` and `tests/test_routing.py` parsing `skills/router/SKILL.md` directly.
- MIT `LICENSE`, `.claude-plugin/plugin.json` manifest, and `CHANGELOG.md` for standardized skill distribution.

### Changed
- Aligned `skills/router/SKILL.md` frontmatter `name` to `router` to match its parent directory per the Agent Skills specification.
- Added `data-non-tabular` cell/ancestor exemption, `networkidle`/rAF stability wait, and Porter-Duff alpha compositing (`resolveBg` and translucent `fg`) in `scripts/ui_runtime_probe.py`.

### Fixed
- Exempted in-process `ASGITransport`, `WSGITransport`, `MockTransport`, and `app=` HTTP clients from `BE_HTTP_MISSING_TIMEOUT` in `scripts/be_gate.py` and aligned `SKIP_DIRS` with `ui_gate.py`.

## [0.1.0] - 2026-11-30

### Added
- 6 active engineering domain skills (`prd`, `ux-design`, `arch`, `frontend`, `backend`, `docs-*`) plus master `router` covering the 11-domain roadmap.
- Zero-dependency deterministic quality gates (`doc_gate.py`, `ui_gate.py`, `be_gate.py`) with 31 bilingual (`zh-CN` / `en`) rules and optional Playwright Chromium probe (`ui_runtime_probe.py`).
