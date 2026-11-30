---
doc_type: architecture
status: active
lang: zh-CN
source_files:
  - skills/router/SKILL.md
  - skills/ux-design/SKILL.md
  - skills/frontend/SKILL.md
  - scripts/doc_gate.py
  - scripts/ui_gate.py
  - scripts/ui_runtime_probe.py
  - locales/zh-CN.json
  - locales/en.json
---

# 系统架构、自动路由与防幻觉边界总览

> updated 2026-11-30 · v0.3-dev

## 1. 项目一句话定位
`dev-skills` 是一套按 11 个软件工程领域模块化演进的自动路由 Agent Skills 集合包与零依赖 Python 确定性质量门禁，遵循 [Skill 4 层微架构规范](skill-micro-architecture.md)，通过渐进加载与分层验证防止 AI 幻觉、规则互搏与文档/UI 漂移。

## 2. 当前已上线模块与职责边界
| 路径 | 职责 | 边界约束 |
|---|---|---|
| `skills/router/SKILL.md` | 总自动路由器：映射 11 个领域，仅加载 `active` 域并声明跨领域仲裁优先级 | 严格 `<= 80` 行，不内联领域细则 |
| `skills/ux-design/SKILL.md` & `references/` | UI/UX 设计决策：4 种 Surface Mode、Refinement/Redesign、OKLCH/WCAG、CJK 排版、真实视觉资产与反 AI 味 | 仅管设计决策，明确页面级零溢出与组件级横向滚动容器的边界 |
| `skills/frontend/SKILL.md` & `references/` | 前端工程实现：6 状态完备、URL-as-state、`AbortController` 竞态保护、频率分级动效物理、`tabular-nums` 与脏数据容错 | 仅管工程执行与验证，遵守 `ux-design` 优先级栈 |
| `scripts/ui_gate.py` | 零依赖 Python 静态 UI 门禁（HTML/CSS/Tailwind/TSX/Vue），三态输出（`PASS` / `FAIL` / `UNKNOWN` + `--strict-unknown`），校验 12 条纯语法/结构硬不变量 | 0 第三方依赖；不靠类名或人类语言词典猜意图，语义项归 L3c 独立评审 |
| `scripts/ui_runtime_probe.py` | 四态可选 Playwright 实时 DOM 探针（`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`），覆盖桌面/移动/`prefers-reduced-motion` | 页面崩溃必报 `ERROR`（exit `1`）；缺浏览器显式 `SKIPPED_MISSING_RUNTIME` |
| `scripts/doc_gate.py` | 零依赖 Python 确定性文档门禁 CLI（`check`、`affected`、`record-failure` + `--max-retries` 熔断与单写入者事件保留式台账） | 支持 CommonMark 围栏/注释/链接与本地图片校验，不修改业务文档正文 |
| `locales/*.json` | 多语言规则包（`zh-CN`、`en`），覆盖全部 21 条文档（9）与 UI（12）静态门禁规则文案 | 单测强制校验双语键集合 100% 一致 |
| `skills/docs-*` | 文档治理套件（初始化、主控、写作、独立只读复审、全库只读体检） | 写审分离，审计模式严禁改文件 |

## 3. 11 领域建设状态与明确未实现范围（防幻觉声明）
- **当前已实现（3 / 11）**：`2. UI/UX 设计（ux）`、`4. 前端工程（frontend）`、`11. 技术文档与知识治理（docs）`。
- **当前尚未实现（8 / 11，均标记为 `planned`）**：`1. 产品/PRD`、`3. 系统架构`、`5. 后端与并发竞态`、`6. 数据与存储`、`7. AI/RAG 工程`、`8. 安全防线`、`9. 测试/测开`、`10. DevOps 与发布`。
- **明确非目标**：不包含需要联网 API Key 的主观打分器、不包含自动 `git commit`/`push`、不包含静态文档站构建链。
