---
doc_type: decision
status: active
lang: zh-CN
source_files:
  - scripts/doc_gate.py
  - scripts/ui_gate.py
  - scripts/be_gate.py
  - scripts/handoff_gate.py
  - scripts/deliver_gate.py
---

# ADR-001：核心静态门禁采用零第三方依赖 Python 标准库实现

> updated 2026-12-04 · v0.1.0

## Context

`dev-skills` 需要被直接克隆或软链到任意业务仓库中运行。如果核心门禁依赖 `node_modules`、PyPI 第三方包或外部 SaaS API，接入方在离线环境或轻量 CI 中会因安装失败而跳过检查。

## Decision

所有核心静态门禁（`doc_gate.py`、`ui_gate.py`、`be_gate.py`、`db_gate.py`、`sec_gate.py`、`test_gate.py`、`ai_gate.py`、`rel_gate.py`、`native_lint.py`、`handoff_gate.py`、`deliver_gate.py`）均基于 Python 3.10+ 标准库（`ast`、`html.parser`、`re`、`json`）实现，保持零第三方依赖（包括 `deliver_gate.py` 的 `UserPromptSubmit`/`SessionStart` 约束锁存、压缩重注与 `SCENARIO_HINT` 注入，以及 `doc_gate.py` 对 `/done/` 归档文档的排除）；需要真实浏览器的 `ui_runtime_probe.py` 作为可选增强层，并在缺少 Playwright 时显式输出 `SKIPPED_MISSING_RUNTIME`；前端测试验收同步采用零依赖可执行 canary 负向夹具替代外部变异测试框架。

## Alternatives

- 引入 `tree-sitter` / `beautifulsoup4` / `pyyaml`：解析更省力，但会强迫每个接入仓库维护额外依赖与虚拟环境。
- 仅靠 LLM 自查 Prompt 约束：零维护成本，但无法提供可复现退出码与 CI 拦截能力。

## Reopen Trigger

当标准库词法/正则解析在目标语言（如复杂 TypeScript/Vue 语法）上出现无法通过小幅状态机修复的高误报率，且接入方普遍已具备统一 Node/Rust 运行时时，重新评估引入可选外部解析器。

> 注（2026-12-17）：核心门禁、Hook、`--format agent` 窄漏斗输出及 `vibecheck` 语义别名联动均继续保持零第三方依赖与无依赖回退；仅在 `[project.optional-dependencies] ast` 提供可选 Tree-sitter 多语言解析加速。

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.
- Diff/Sandbox Hardening: `deliver_gate` decodes non-ASCII/POSIX raw-byte/dot-dir `--diff-base` paths (`os.fsdecode`), fails closed on `l3b_runner` under `--fail-on critical`, and surfaces `PARTIAL_PASS` / `skipped_engines` in SARIF (`executionSuccessful: true`)/summary/`action.yml`; `l3b_runner` adds install hints; `heavy_sandbox` ignores SQL keywords inside quoted/dollar-quoted/`E'...'` literals (`v0.5.0`).
