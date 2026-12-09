# dev-skills 文档主索引（docs/INDEX.md）

本文件仅做导航索引，严禁内联长篇正文。新会话 AI 请先读本页与架构总览，即可掌握仓库全局边界与各领域 Skill 实现状态。

## 架构与核心设计
- [系统架构、自动路由与防幻觉边界总览](architecture/overview.md) — 总路由机制、已上线模块、11 领域建设状态与明确未实现范围。
- [Skill 4 层微架构规范](architecture/skill-micro-architecture.md) — 11 领域统一建域蓝图（合约层、知识切片层、分层验证引擎、回归与变体测试层）与按需启用边界。

## 质量红线与失败沉淀
- [反面素材库（Anti-Patterns）](anti-patterns/catalog.md) — 流水账、虚构现状、源码照抄等典型错例与正例对照。
- [门禁失败教训库（Failure Ledger）](failures.md) — 由 `scripts/doc_gate.py record-failure` 自动去重写入的历史失败记录。

- [外部高星开源仓库扫描记录（v0.5）](research/external-benchmark-v05.md) — `fsft`（737 文件 1.43s）、`gin`（0 findings）与 `serde_json` 实测。
- [5 域全局深度审计复盘（v2 `603866f`）](research/audit-global-5domains.md) — 安全、前端/UX、后端/底座、路由/文档与评测/CI 全量 P0/P1 缺陷与代差清单。

## 规划与架构决策
- [v0.7 生产研发与团队协作痛点清单](plans/done/v0.7-team-and-prod-hardening.md) — Rust `#[cfg(test)]`、分级阻断、`--diff-base` 跨文件索引、可移植团队 Hook、带过期审计 `gate-ignore` 与 `.dev-skills.json` 配置。
- [v0.6 外部优先接入闭环计划](plans/done/v0.6-external-adoption.md) — `--diff-base` 增量行级门禁、SARIF 2.1.0 + `action.yml` 与 `uvx` CLI 入口。
- [v0.5 跨层契约与生命周期防漏计划](plans/done/v0.5-contract-and-lifecycle.md) — `contract_gate.py`、Diff 绑定 `Stop` 单测、非空迁移回放、Go/Rust 门禁与 `/compact` 恢复。
- [v0.4 生产环境与 Harness 痛点防护强化计划](plans/done/v0.4-production-hardening.md) — Bash 破坏性命令拦截、Slopsquatting 校验、隐形后门审计、Doom-Loop 熔断与生产门禁。
- [v0.3 超一线强化路线图与待办清单](plans/done/v0.3-tier1-roadmap.md) — Hook 状态机、规则消融减法、多语言深度与 Skill 安全审计待办。
- [v0.9 前端 One-Shot 视觉能力吸纳计划](plans/done/v0.9-frontend-oneshot-absorption.md) — `visual-presets.md`、`DESIGN.md` 自动脚手架、Hero-First 冷审、`ui_runtime_probe` CLS/`--stress` 压测与 `mobile-native` 硬规则。
- [v1 统一交付卡口 PRD](plans/v1-deliver-gate-prd.md) — `deliver_gate.py` 的 CAP-01/02 能力与 Hook 契约。
- [v2 四层轻重分流门禁架构演进计划](plans/done/v2-tiered-engine.md) — Tier 0–3 架构重构路线（`repo_index.py`、符号漂移与 `--fix`、重型沙盒闭环）。
- [ADR-001：零第三方依赖标准库门禁](decisions/001-zero-dep-gates.md) — 核心门禁采用零依赖 Python 标准库实现的技术决策。
- [ADR-002：共享扫描上下文与可选语义 Provider 策略边界](decisions/002-semantic-providers-and-scan-context.md) — `ScanContext` 进程内共享、回滚开关与可选语义前端降级策略。
- [research/ablation-30-ledger.md](research/ablation-30-ledger.md) — 32 用例跨语言内部对照账本（非独立留出集）
| [rules.md](rules.md) | Rule reference & SARIF anchor index (`123` rules) | `locales/*.json` |
