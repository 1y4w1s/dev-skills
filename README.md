# dev-skills

[English](README.en.md)

给 **Claude Code / Codex / Cursor** 使用的工程规范 Skills 与本地静态检查工具（Python 3.10+，核心门禁零第三方依赖）。

写代码时光靠长 Prompt 叮嘱，模型照样会吞异常、写假断言、漏掉无超时请求。`dev-skills` 把规范拆成按需加载的领域手册，并用本地脚本在提交或工具调用前直接卡点——默认配合 `--diff-base` 只查你本次改动的行，小项目用 `--profile auto` 自动走轻量检查，不硬套重型文档或发布流程。

---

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
- uses: 1y4w1s/dev-skills@0.6.1 # 建议在生产 CI 中锁定 40 位 Commit SHA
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
python scripts/deliver_gate.py check . --exclude tests/fixtures/ui-slop-before --exclude tests --tier fast

# 全量检查（追加 semgrep / squawk / actionlint 等外部引擎；缺引擎时加 --allow-skipped-engines 输出 PARTIAL_PASS）
python scripts/deliver_gate.py check . --exclude tests/fixtures/ui-slop-before --exclude tests --tier full

# Playwright 4 视口 DOM 探针（支持 --interact / --urls / --save / --compare；未安装时显式返回 SKIPPED_MISSING_RUNTIME）
python scripts/ui_runtime_probe.py tests/fixtures/ui-slop-after/index.html --format json

# 本地增量守护进程（首次冷扫后复用 mtime 指纹缓存）
python scripts/deliver_gate.py serve --port 18765
python scripts/deliver_gate.py check . --daemon-port 18765

# 本仓库自检与评测（含 35 条独立盲测任务与 600+ 野生负样本/蜕变评测）
python evals/run_eval.py validate && python evals/run_eval.py smoke && python scripts/eval_corpus.py --mode negatives && pytest -q
```

---

## 外部实测与盲测结果

所有门禁结论只代表“静态规则/探针未报错”，不能替代业务端到端测试。完整外部评测见 [docs/research/external-benchmark-v05.md](docs/research/external-benchmark-v05.md)。

| 测试对象 | 规模 / 条件 | 结果与耗时 |
|---|---|---|
| `fastapi/full-stack-fastapi-template` | 737 个文件，全量扫描 | **1.43s**，`be_gate` / `contract_gate` / `db_gate` 0 误报 |
| `gin-gonic/gin` | 99 个 Go 文件 | **0 误报** |
| `serde-rs/json` | 72 个 Rust 文件 | **0.12s**，自动跳过 `build.rs` 与 `#[cfg(test)]` |
| 26 题外部盲测（52 臂对照） | 加载 vs 不加载本仓库 | 静态通过率 **46.2% → 96.2%**，Playwright 实测 **92.3%** |
| 9,550 文件存量仓库 | `deliver_gate.py hook` 增量钩子 | 单次耗时 **0.27s–0.29s** |

---

## 模块与规则清单（11 / 11 已上线）

- **已上线（Active · 11）**：**1. 产品/PRD** · **2. UI/UX 设计** · **3. 系统架构** · **4. 前端工程** · **5. 后端与并发** · **6. 数据与存储** · **7. AI/RAG 工程** · **8. 安全防线** · **9. 测试/测开** · **10. DevOps 与发布** · **11. 文档与知识治理**
- **规划中（Planned · 0）**：无

工作流分成三段：前置分流（连续失败 2 次强制止损的 `systematic-debugging`、高危改动提示的 `change-impact`）→ 11 个按需加载的工程域 Skill → 9 个零依赖 Python 门禁（locales/ 共 111 条已声明规则：13 条文档 + 19 条 UI + 17 条后端 + 22 条安全 + 9 条存储 + 9 条测试 + 8 条 AI/RAG + 9 条发布 + 5 条契约）与 Tier 1/2 外部探针。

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
| 应用安全 | `skills/security/` | `scripts/sec_gate.py`（22）· `semgrep` · `zizmor` |
| 测试防作弊 | `skills/testing/` | `scripts/test_gate.py`（9）· `--diff-base` |
| 发布与运维 | `skills/release/` | `scripts/rel_gate.py`（9）· `hadolint` · `actionlint` |
| 文档治理与漂移审计 | `skills/docs-{init,orchestrator,worker,reviewer,audit}/` | `scripts/doc_gate.py`（13） |

完整文档索引见 [docs/INDEX.md](docs/INDEX.md)。
