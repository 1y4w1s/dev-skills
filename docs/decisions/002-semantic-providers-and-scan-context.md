---
doc_type: decision
status: active
lang: zh-CN
source_files:
  - scripts/gate_common.py
  - scripts/repo_index.py
  - scripts/doc_gate.py
  - scripts/deliver_gate.py
---

# ADR-002：共享扫描上下文与可选语义 Provider 策略边界

> updated 2026-12-17 · v0.9.0

## Context

`ADR-001` 确立了核心静态门禁基于 Python 标准库零第三方依赖运行的底线，并保留了在复杂多语言语义场景下重新评估外部解析器的 Reopen Trigger。随着多语言规则与 `deliver_gate` 调度门禁数量增长，独立全量遍历与重复构建 `RepoIndex` 带来了显著的进程内冗余 I/O；同时，跨函数类型求解与过程间污点追踪需要桥接各语言原生语义前端（如 `go/types`、`pyright`、`tsc`、`semgrep`），且必须避免在开发机缺失外部工具时静默退化为虚假通过。

## Decision

1. **进程内共享 `ScanContext`**：`deliver_gate.py` 通过 `gate_common.py` 的 `scan_context` 在单次门禁执行周期内共享唯一超集文件遍历、源码读取缓存与 `RepoIndex` 实例，保持各门禁独立 CLI 向后兼容；支持通过环境变量 `DEV_SKILLS_NO_CTX=1` 一键回退到无上下文模式。
2. **触发 `ADR-001` Reopen（语义 Provider 分层）**：Tier 0/1 核心静态门禁继续保持零第三方依赖与无依赖可运行；可选外部语义前端（含互补前哨 `vibecheck` 的版本化 JSON 与语义别名去重协议）统一通过可选桥接接入。缺失外部 Provider 时默认仅在显式允许降级场景下标记 `PARTIAL_PASS` 或显式告警，严格模式下必须显式阻断或按 `.dev-skills.json` 策略矩阵判定，禁止静默豁免。

## Alternatives

- 在纯 Python 中重写全语言类型推导与过程间 SSA 引擎：维护成本过高，且难以跟上各语言编译器语义演进。
- 直接强制所有仓库安装全部外部编译器/LSP 才能运行 Hook：破坏轻量接入体验，在部分开发机（如缺少 `tsc`/`pyright`/`semgrep` 的 Windows 环境）无法使用。
