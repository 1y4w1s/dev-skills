# dev-skills

[English README](README.md)

**模块化自动路由 Agent Skills 集合包 + 零依赖 Python 确定性质量门禁（11 领域工程路线图，全部 11 个工程域已上线：产品/PRD、UI/UX 设计、系统架构、前端工程、后端与并发、数据与存储、AI/RAG 工程、安全防线、测试/测开、DevOps 与发布、技术文档治理）。**

> **使用方式**：仓库即分发——直接克隆并在你的项目或 Agent 宿主中引用 `skills/` 与 `scripts/`，不作为 PyPI 第三方包发布。

## 核心机制

1. **按任务自动路由（`skills/router/SKILL.md`）**：按当前任务域与阶段仅加载 1~2 个 `active` 领域 Skill（含 `docs-*` 子路由、跨领域仲裁优先级与冲突升级路径），杜绝上下文膨胀和左右脑互搏。
2. **零依赖确定性门禁（`scripts/doc_gate.py`、`scripts/ui_gate.py`、`scripts/be_gate.py`、`scripts/db_gate.py`、`scripts/sec_gate.py`、`scripts/test_gate.py`、`scripts/ai_gate.py`、`scripts/rel_gate.py`）**：基于 Python 3.10+ 标准库词法/解析器/AST 执行检查，配套双语规则包（`locales/zh-CN.json`、`locales/en.json`，覆盖 81 条已声明规则：74 条静态不变量 + 7 条编码故障规则，共 12 条文档 + 13 条 UI + 7 条后端 + 17 条安全 + 8 条存储 + 8 条测试 + 8 条 AI/RAG + 8 条发布）；四门禁统一支持 `--write-baseline <file>`、`--baseline <file>`（按出现次数计数并绑定仓库根）与行内 `gate-ignore: <RULE_ID>` 抑制；`ui_gate.py` 还支持 `--doctrine` 输出 `anti-slop.md` 静态警告（覆盖 `html/css/scss/vue` 及 `.tsx`/`.jsx` 类名检查；完整视觉与内联样式审查仍在 L3c；静态门禁通过仅代表语法合规，**不代表视觉验收**，UI 交付仍需 L3c 独立审查）；其中 `doc_gate.py` 还支持 `--profile`（`general`/`prd`/`adr`/`architecture`/`ux`）、`--frontmatter-mode`、`--tracked-only`、`--ignore-link-prefix`、受影响文档追踪（`affected`）、单写入者事件保留式去重失败台账（`docs/failures.md`）与重试熔断（`record-failure --max-retries 2`，超限返回退出码 `2`）。
3. **可选运行时真实 DOM 探针（`scripts/ui_runtime_probe.py`）**：四态合约（`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`），基于 Playwright 检查桌面 `1440x900`、半屏 `820x900`、移动 `375x812` / `320x568`、`data-non-tabular` 豁免及 `prefers-reduced-motion: reduce` 下的溢出、破图、对比度、热区、等宽数字与减动效抑制；页面崩溃返回 `ERROR`（退出码 `1`），缺少浏览器运行时显式输出 `SKIPPED_MISSING_RUNTIME`（代表 L3b 未执行，必须在 L3c 中披露；加 `--require-runtime` 返回退出码 `3`）。
4. **多语言原生 Linter 聚合器（`scripts/native_lint.py`）**：按仓库语言自动聚合 `ruff`、`tsc --noEmit`、`go vet`、`cargo clippy`，缺失工具链时显式输出 `SKIPPED_MISSING_RUNTIME`（加 `--require-runtime` 返回退出码 `3`）。
5. **跨阶段契约与过期门禁（`scripts/handoff_gate.py`）**：校验 `PRD -> Arch -> Impl`（`--impl`、`--manifest`）交接完整性（`CAP-xx`、`BND-xx`、未闭环 `OQ-xx` 阻塞项）及 `stamp` SHA256 清单新鲜度。
6. **一键交付卡口与宿主 Hook（`scripts/deliver_gate.py`）**：统一 `check` / `hook` 入口（支持 `--tier {fast,full}` 分层调度），支持 `--exclude <路径前缀>`（作用于 `doc_gate`/`ui_gate`/`be_gate`/`sec_gate`）、`stop_hook_active`、`Stop`（`decision: block`）与 `PreToolUse`（`hookSpecificOutput.permissionDecision: deny`，自动放行 `Read`/`Glob`/`Grep` 等只读工具）标准输入 JSON；按条件校验 `doc_gate`（存在 `docs/` 时）、`ui_gate`、`be_gate` 与 `sec_gate`（传 `--prd`/`--arch` 时联动 `handoff_gate`，传 `--require-runtime --html` 时联动 `ui_runtime_probe`；`--tier full` 联动 `scripts/l3b_runner.py` 挂载可选 `semgrep`/`squawk`/`zizmor`/`actionlint`/`hadolint`、SQLite 迁移升级回放与 `/readyz` HTTP 故障注入探针）。
7. **盲测 A/B 评测集（`evals/run_eval.py`、`evals/tasks.json`）**：覆盖全部 11 个活跃域的 26 条独立盲测任务（支持 `validate`、`prepare --blind`、`grade --require-runtime --out --min-with-skill`），默认严格拦截 `UNKNOWN`（`grade` 默认要求全部任务通过才退出 `0`，可用 `--min-with-skill` 、`--allow-fail` 或 `--allow-unknown` 覆盖），离线量化 `bare` 与 `with_skill` 通过率差异。

## 11 领域建设状态（当前 11 / 11 已上线）

| 当前状态 | 覆盖领域 |
|---|---|
| **已上线（Active · 11）** | **1. 产品/PRD**（`skills/prd/`）· **2. UI/UX 设计**（`skills/ux-design/`）· **3. 系统架构**（`skills/arch/`）· **4. 前端工程**（`skills/frontend/`、`scripts/ui_gate.py`、`scripts/ui_runtime_probe.py`、`examples/ui-slop-before\|after/`）· **5. 后端与并发**（`skills/backend/`、`scripts/be_gate.py`）· **6. 数据与存储**（`skills/storage/`、`scripts/db_gate.py`）· **7. AI/RAG 工程**（`skills/ai/`、`scripts/ai_gate.py`、`scripts/rel_gate.py`）· **8. 安全防线**（`skills/security/`、`scripts/sec_gate.py`）· **9. 测试/测开**（`skills/testing/`、`scripts/test_gate.py`）· **10. DevOps 与发布**（`skills/release/`、`scripts/rel_gate.py`）· **11. 技术文档与知识治理**（`skills/docs-*`、`scripts/doc_gate.py`） |
| **规划中（Planned · 0）** | 无 |

## 在其他项目里直接接入（2 步）

1. **加载 Skills**：克隆本仓库，将 `skills/` 复制或软链到你的 AI 宿主目录（如 `~/.claude/skills/` 或 `<你的项目>/.claude/skills/`），并在项目 `CLAUDE.md` 中指明总入口 `skills/router/SKILL.md`。
2. **运行确定性门禁**：将 `scripts/` 与 `locales/` 一并拷入目标仓库，或直接跨目录调用（`python <dev-skills路径>/scripts/doc_gate.py check . --lang zh-CN`），仅需 Python 3.10+，零第三方依赖。

## 快速上手

```bash
# 运行文档自动化门禁（中英文双语）
python scripts/doc_gate.py check . --lang zh-CN
python scripts/doc_gate.py self-test
python scripts/doc_gate.py check . --lang en --format json

# 运行前端静态门禁（before 必红，after 必绿）
python scripts/ui_gate.py check examples/ui-slop-before --lang zh-CN
python scripts/ui_gate.py check examples/ui-slop-after --lang zh-CN --doctrine
python scripts/ui_gate.py self-test

# 运行真实 DOM 探针（无 Playwright 时显式报 SKIPPED_MISSING_RUNTIME）
python scripts/ui_runtime_probe.py examples/ui-slop-after/index.html --format json

# 运行 Python 后端 AST 静态门禁
python scripts/be_gate.py check scripts --lang zh-CN --strict-unknown
python scripts/be_gate.py self-test

# 运行一键交付门禁（自动联动 doc_gate / ui_gate / be_gate / sec_gate）
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before

# 运行多语言原生 linter 聚合与跨阶段交接门禁
python scripts/native_lint.py check .
python scripts/handoff_gate.py self-test

# 校验盲测套件并生成盲测工作区
python evals/run_eval.py validate
python evals/run_eval.py prepare --out .evals_run1

# 零依赖运行全量单元测试
python -m unittest discover -s tests -v
```

完整文档导航见 [docs/INDEX.md](docs/INDEX.md)。
