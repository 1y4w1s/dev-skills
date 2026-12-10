# dev-skills

[English](README.en.md)

给 **Claude Code / Codex / Cursor** 用的工程 Skills 与本地静态门禁（Python 3.10+，核心门禁零第三方依赖）。

规则按领域拆在 `skills/` 下，不靠一条超长 `CLAUDE.md` 硬撑。本地 Hook 和 `deliver_gate.py` 会在接单、改文件前和收尾时卡点——默认配合 `--diff-base` 只查你本次改动的行，小项目用 `--profile auto` 自动降为轻量检查。

## 怎么工作

| 阶段 | 触发入口 | 实际动作 |
|---|---|---|
| 收到指令 | `UserPromptSubmit` hook | 按意图与模式关键词（`normal` / `rush` / `strict` / `overhaul`）自动注入对应 `SKILL.md`；短确认直接放行已对齐任务 |
| 语义定级 | `deliver-gate intake` | 记录本次任务的风险等级（`low` / `high`）、模式和涉及领域，决定直接修改还是先停一步对齐 |
| 改文件前 | `PreToolUse` hook | 只扫描目标文件；若定级为低风险却改到 `.sql`、迁移、鉴权、支付、订单、锁等路径，强制弹出运行时风险提醒；`overhaul` 模式下未先出 `.html` 预览就改前端生产文件时提醒先出预览 |
| 收尾 / CI | `Stop` hook · `check` | 按 `--diff-base` 跑对应门禁；`rush` 模式仅阻断 `critical` 并把非致命项记入延迟队列，切回 `normal` 时回放 |

## 30 秒试跑

不需要克隆仓库，直接在现有项目根目录试跑（只检查相对 `origin/main` 的新增/修改行）：

```bash
# 1) 一键接入当前项目（自动写宿主 Hook、生成 .dev-skills.json 并封存历史存量告警）
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init .
# 文件重命名/重构后仅刷新存量基线（不重写 Hook）：
# uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init . --refresh
# 未装 uv 时可用 pipx：
# pipx run --spec git+https://github.com/1y4w1s/dev-skills deliver-gate init .

# 2) 或者不写任何配置，直接只查本次改动行
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate check . --diff-base auto --profile auto
```

接入 GitHub PR（输出 SARIF 2.1.0 行级告警）：

```yaml
- uses: 1y4w1s/dev-skills@0.9.0 # 建议在生产 CI 中锁定 40 位 Commit SHA
  with:
    diff-base: origin/${{ github.base_ref }}
    profile: standard
```

同步 Skills 到本地宿主（同步前会自动跑 `sec_gate.py` 检查提示注入与凭据外泄）：

```bash
python scripts/install_skills.py --host claude --dry-run
python scripts/install_skills.py --host claude   # 支持 claude | codex | cursor | --dest <目录>
```

---

## 按项目体量选 Profile

| Profile | 适用场景 | 实际会跑什么 |
|---|---|---|
| `auto` | 默认推荐给不确定体量的本地项目 | 无 CI 且代码文件 `< 40` 个时自动降为 `lite`，否则按 `standard` |
| `lite` | 个人脚本、原型、单人小项目 | 只跑核心安全与代码门禁（`sec_gate` / `be_gate` / `ui_gate`，有 SQL/迁移时跑 `db_gate`），跳过文档、发布、契约仪式 |
| `standard` | 常规团队项目、PR 增量卡点 | 全套静态门禁 + 告警记录，`unknown` 不阻断 |
| `strict` | 发布前严格验收（CLI 默认值） | 全套门禁且对未判定 `unknown` 严格失败 |

常用本地命令：

```bash
# 快速检查（Tier 0 静态门禁 + SQLite 迁移回放）
python scripts/deliver_gate.py check . --exclude evals/canaries/ui-slop-before --exclude tests --tier fast

# 全量检查（追加 semgrep / squawk / actionlint 等外部引擎；缺引擎时加 --allow-skipped-engines 输出 PARTIAL_PASS）
python scripts/deliver_gate.py check . --exclude evals/canaries/ui-slop-before --exclude tests --tier full

# Playwright 4 视口 DOM 探针（支持 --interact / --urls / --save / --compare；未安装时显式返回 SKIPPED_MISSING_RUNTIME）
python scripts/ui_runtime_probe.py tests/fixtures/ui-slop-after/index.html --format json

# 本地增量守护进程（首次冷扫后复用 mtime 指纹缓存）
python scripts/deliver_gate.py serve --port 18765
python scripts/deliver_gate.py check . --daemon-port 18765

# 本仓库自检与回归评测（35 条内部任务结构检查 + 合成负样本/蜕变回归）
python evals/run_eval.py validate && python evals/run_eval.py smoke && python scripts/eval_corpus.py --mode negatives && pytest -q
```

---

## 外部仓库扫描记录

所有门禁结论只代表“静态规则/探针未报错”，不能替代业务端到端测试或人工标注的精确率评测。完整扫描记录见 [docs/research/external-benchmark-v05.md](docs/research/external-benchmark-v05.md)。

| 测试对象 | 规模 / 条件 | 实测耗时与命中数 |
|---|---|---|
| `fastapi/full-stack-fastapi-template` | 737 个文件，全量扫描 | **1.43s**，`be_gate` / `contract_gate` / `db_gate` 0 条命中 |
| `gin-gonic/gin` | 99 个 Go 文件 | **0 条命中**（`be_gate`） |
| `serde-rs/json` | 72 个 Rust 文件 | **0.12s**，自动跳过 `build.rs` 与 `#[cfg(test)]` |
| 9,550 文件存量仓库 | `deliver_gate.py hook` 增量钩子 | 单次耗时 **0.27s–0.29s** |

---

## 模块与规则清单（11 / 11 已上线）

- **已上线（Active · 11）**：**1. 产品/PRD** · **2. UI/UX 设计** · **3. 系统架构** · **4. 前端工程** · **5. 后端与并发** · **6. 数据与存储** · **7. AI/RAG 工程** · **8. 安全防线** · **9. 测试/测开** · **10. DevOps 与发布** · **11. 文档与知识治理**
- **规划中（Planned · 0）**：无

工作流分成三段：前置分流（连续失败 2 次强制止损的 `systematic-debugging`、高危改动提示的 `change-impact`）→ 11 个按需加载的工程域 Skill → 9 个零依赖 Python 门禁（locales/ 共 125 条已声明规则：13 条文档 + 24 条 UI + 22 条后端 + 23 条安全 + 11 条存储 + 9 条测试 + 9 条 AI/RAG + 9 条发布 + 5 条契约）与 Tier 1/2 外部探针。

| 领域 / 作用 | Skill 目录 | 对应门禁脚本（规则数） |
|---|---|---|
| 前置排障 / 变更影响 | `skills/systematic-debugging/`, `skills/change-impact/` | `deliver_gate.py hook` |
| 产品与需求（PRD） | `skills/prd/` | `doc_gate.py --profile prd` · `handoff_gate.py` |
| UI / UX 设计 | `skills/ux-design/` | `doc_gate.py --profile ux` · `ui_runtime_probe.py` |
| 系统架构（ADR） | `skills/arch/` | `doc_gate.py --profile adr` · `handoff_gate.py` |
| 前端工程 | `skills/frontend/` | `scripts/ui_gate.py`（19）· `scripts/ui_runtime_probe.py` |
| 后端与跨端契约 | `skills/backend/` | `scripts/be_gate.py`（17）· `scripts/contract_gate.py`（5） |
| 数据库与迁移 | `skills/storage/` | `scripts/db_gate.py`（9）· `scripts/l3b_runner.py`（SQLite / `squawk`） |
| AI / RAG 工程 | `skills/ai/` | `scripts/ai_gate.py`（8） |
| 应用安全 | `skills/security/` | `scripts/sec_gate.py`（23）· `semgrep` · `zizmor` |
| 测试防作弊 | `skills/testing/` | `scripts/test_gate.py`（9）· `--diff-base` |
| 发布与运维 | `skills/release/` | `scripts/rel_gate.py`（9）· `hadolint` · `actionlint` |
| 文档治理与漂移审计 | `skills/docs-{init,orchestrator,worker,reviewer,audit}/` | `scripts/doc_gate.py`（13） |

完整文档索引见 [docs/INDEX.md](docs/INDEX.md)。
