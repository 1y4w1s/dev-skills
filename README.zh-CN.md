# dev-skills

[English README](README.md)

**模块化自动路由 Agent Skills 集合包 + 零依赖 Python 确定性质量门禁（11 领域工程路线图，当前已上线 3 个活跃域：技术文档治理、UI/UX 设计、前端工程）。**

## 核心机制

1. **按任务自动路由（`skills/router/SKILL.md`）**：按当前任务域与文件信号，仅加载 1~2 个 `active` 领域 Skill，杜绝上下文膨胀和左右脑互搏。
2. **零依赖确定性门禁（`scripts/doc_gate.py`、`scripts/ui_gate.py`）**：基于 Python 3.10+ 标准库词法/解析器执行检查，配套双语规则包（`locales/zh-CN.json`、`locales/en.json`），支持单写入者事件保留式去重失败台账与重试熔断（`record-failure --max-retries 2`，超限返回退出码 `2`）。
3. **可选运行时真实 DOM 探针（`scripts/ui_runtime_probe.py`）**：四态合约（`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`），基于 Playwright 检查桌面 `1440x900`、移动 `375x812` 及 `prefers-reduced-motion: reduce` 下的溢出、破图、对比度、热区、等宽数字与减动效抑制；页面崩溃返回 `ERROR`（退出码 `1`），缺少浏览器运行时显式输出 `SKIPPED_MISSING_RUNTIME`（加 `--require-runtime` 返回退出码 `3`）。

## 11 领域建设状态（当前 3 / 11 已上线）

| 当前状态 | 覆盖领域 |
|---|---|
| **已上线（Active · 3）** | **2. UI/UX 设计**（`skills/ux-design/`）· **4. 前端工程**（`skills/frontend/`、`scripts/ui_gate.py`、`scripts/ui_runtime_probe.py`、`examples/ui-slop-before\|after/`）· **11. 技术文档与知识治理**（`skills/docs-*`、`scripts/doc_gate.py`） |
| **规划中（Planned · 8）** | 1. 产品/PRD · 3. 系统架构 · 5. 后端与并发竞态 · 6. 数据与存储 · 7. AI/RAG 工程 · 8. 安全防线 · 9. 测试/测开 · 10. DevOps 与发布 |

## 快速上手

```bash
# 运行文档自动化门禁（中英文双语）
python scripts/doc_gate.py check . --lang zh-CN
python scripts/doc_gate.py check . --lang en --format json

# 运行前端静态门禁（before 必红，after 必绿）
python scripts/ui_gate.py check examples/ui-slop-before --lang zh-CN
python scripts/ui_gate.py check examples/ui-slop-after --lang zh-CN

# 运行真实 DOM 探针（无 Playwright 时显式报 SKIPPED_MISSING_RUNTIME）
python scripts/ui_runtime_probe.py examples/ui-slop-after/index.html --format json

# 零依赖运行全量单元测试
python -m unittest discover -s tests -v
```

完整文档导航见 [docs/INDEX.md](docs/INDEX.md)。
