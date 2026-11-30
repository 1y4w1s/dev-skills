# dev-skills 文档主索引（docs/INDEX.md）

本文件仅做导航索引，严禁内联长篇正文。新会话 AI 请先读本页与架构总览，即可掌握仓库全局边界与各领域 Skill 实现状态。

## 架构与核心设计
- [系统架构、自动路由与防幻觉边界总览](architecture/overview.md) — 总路由机制、已上线模块、11 领域建设状态与明确未实现范围。
- [Skill 4 层微架构规范](architecture/skill-micro-architecture.md) — 11 领域统一建域蓝图（合约层、知识切片层、分层验证引擎、回归与变体测试层）与按需启用边界。

## 质量红线与失败沉淀
- [反面素材库（Anti-Patterns）](anti-patterns/catalog.md) — 流水账、虚构现状、源码照抄等典型错例与正例对照。
- [门禁失败教训库（Failure Ledger）](failures.md) — 由 `scripts/doc_gate.py record-failure` 自动去重写入的历史失败记录。
