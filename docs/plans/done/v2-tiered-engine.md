---
doc_type: plan
status: accepted
lang: zh-CN
source_files:
  - scripts/repo_index.py
  - scripts/doc_gate.py
  - scripts/sec_gate.py
  - scripts/be_gate.py
  - scripts/heavy_sandbox.py
  - scripts/ui_runtime_probe.py
  - scripts/ablation_bench.py
  - scripts/deliver_gate.py
---

# v2 四层轻重分流门禁架构演进计划

> updated 2026-12-04 · v0.4.0

## 目标
在不牺牲高阶验证深度的前提下，将 `dev-skills` 从单文件静态脚本集合重构为四层正交引擎（Tier 0 毫秒 Hook、Tier 1 共享增量索引、Tier 2 统一确定性自愈、Tier 3 重型沙盒验证），支撑全线工程域向 9.0+ 演进。

## 分阶段清单
- [x] **Phase 1 · 共享增量索引与文档自愈**：落地 `scripts/repo_index.py`（Python AST + JS/TS 符号/鉴权/I/O 索引与哈希缓存），为 `doc_gate` 接入 `DOC_BROKEN_SYMBOL_REF` 符号漂移检查与 `--fix` 规则计数自动同步。
- [x] **Phase 2 · 跨文件安全/后端图与统一 Fixer 总线**：`sec_gate` 与 `be_gate` 消费 `repo_index.py` 实现跨文件 BOLA 与跨函数 N+1 追踪，统一 `deliver_gate check --fix` 确定性修复入口。
- [x] **Phase 3 · 重型沙盒闭环**：在 `deliver_gate --tier heavy` 接入 `scripts/heavy_sandbox.py`（Diff 级 AST 变异测试探针、容器化 Postgres/SQLite 迁移回放与 `/readyz` 静态假仪表检测）。
- [x] **Phase 4 · 交互探针与多模型消融基准**：升级 `scripts/ui_runtime_probe.py`（WCAG 可访问名称与键盘 Tab/焦点环探针），补齐 `scripts/ablation_bench.py`（32 用例跨语言消融基准，Recall=1.0/Precision=1.0）与 `docs/research/ablation-30-ledger.md`。

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.
- Diff/Sandbox Hardening: `deliver_gate` decodes non-ASCII/POSIX raw-byte/dot-dir `--diff-base` paths (`os.fsdecode`), fails closed on `l3b_runner` under `--fail-on critical`, and surfaces `PARTIAL_PASS` / `skipped_engines` in SARIF (`executionSuccessful: true`)/summary/`action.yml`; `l3b_runner` adds install hints; `heavy_sandbox` ignores SQL keywords inside quoted/dollar-quoted/`E'...'` literals (`v0.5.0`).
