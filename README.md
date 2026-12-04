# dev-skills

[English README (README.en.md)](README.en.md)

**沙漏型 Agent Skills 与零依赖 Python 确定性质量门禁**——用“上漏斗反偷懒工作流（`systematic-debugging` / `change-impact`）+ 11 个垂直工程领域树 + `<0.3s` 宿主 Hook 与多层客观验证”取代纯文字 Prompt 祈祷。

> **外部开源实测（[完整报告](docs/research/external-benchmark-v05.md)）**：`fastapi/full-stack-fastapi-template`（737 文件 **1.43s**，`be_gate`/`contract_gate`/`db_gate` 0 误报）、`gin-gonic/gin`（99 个 Go 文件 **0 误报**）、`serde-rs/json`（72 个 Rust 文件 **0.12s** 跳过 `build.rs`/`#[cfg(test)]`）。
>
> **内部盲测数据**：在 26 道题（52 臂）外部盲测中，加载本仓库将通过率从 **46.2% 提升至 96.2%**（含真实 Playwright DOM 探针 **92.3%**，隐蔽工程陷阱 **0% -> 100%**）；在 9,550 个文件的存量项目上，`deliver_gate.py hook` 单次增量校验耗时 **0.27s–0.29s**。

---

## 核心架构：双漏斗 + 领域树（沙漏拓扑）

```text
用户需求
   │
   ▼  上漏斗（跨领域前置收敛）
   ├─ systematic-debugging  ──► PostToolUse 连续 2 次失败强制止损 + 最小复现协议
   └─ change-impact         ──► PreToolUse 高危路径提示 + 调用方扫描 + 多域组合激活
   │
   ▼  中层领域树（11 个活跃工程域 · 按需懒加载 references/*.md）
   ├─ prd · ux-design · arch · frontend · backend · storage
   └─ ai · security · testing · release · docs-{init,orchestrator,worker,reviewer,audit}
   │
   ▼  下漏斗（deliver_gate.py 统一确定性收口）
   ├─ Tier 0：9 个零依赖 Python AST/词法门禁（locales/ 共 104 条已声明规则：13 条文档 + 14 条 UI + 17 条后端 + 21 条安全 + 9 条存储 + 9 条测试 + 8 条 AI/RAG + 9 条发布 + 4 条契约）
   ├─ Tier 1：l3b_runner.py（semgrep / squawk / zizmor / actionlint / hadolint / tsc / golangci-lint / cargo clippy）
   └─ Tier 2：Playwright 4 视口真实 DOM 探针 · SQLite 迁移升级回放 · /readyz HTTP 故障注入
```

---

## 2 分钟快速上手

仅需 **Python 3.10+**，核心门禁零强制第三方依赖。

### 0. 30 秒零配置试跑你的现有项目（只卡本次改动行）

```bash
# 无需克隆本仓库，直接用 uvx 只扫描你当前分支相对 main 的改动行（零历史噪音）
uvx --from git+https://github.com/1y4w1s/dev-skills dev-skills-gate check . --diff-base origin/main --profile standard
```

或在 GitHub PR 工作流中接入官方复合 Action（支持行级 SARIF 告警）：

```yaml
- uses: 1y4w1s/dev-skills@main
  with:
    diff-base: origin/${{ github.base_ref }}
    profile: standard
```

### 1. 一键同步 Skills 到本地宿主（带前置安全审计）

`scripts/install_skills.py` 会在同步前自动调用 `sec_gate.py`（`SEC_SKILL_INJECTION_OR_EXFIL`）拦截提示注入与凭据外泄风险：

```bash
python scripts/install_skills.py --host claude --dry-run
python scripts/install_skills.py --host claude   # 支持 claude | codex | cursor | --dest <目录>
```

### 2. 运行统一交付门禁

```bash
# 快速静态全扫（默认 --tier fast：仅 Tier 0 静态门禁）
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before --exclude tests --tier fast

# 全量校验（追加 Tier 1 专业引擎与 SQLite 迁移升级回放，默认 fail-closed；缺可选引擎时可显式加 --allow-skipped-engines 输出 PARTIAL_PASS）
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before --exclude tests --tier full

# 运行真实 DOM 探针（缺 Playwright 时显式报 SKIPPED_MISSING_RUNTIME）
python scripts/ui_runtime_probe.py examples/ui-slop-after/index.html --format json

# 多语言原生 Linter 聚合（ruff / tsc / go vet / cargo clippy）
python scripts/native_lint.py check .
```

### 3. 运行评测校验与单测（35 条独立盲测任务）

```bash
python evals/run_eval.py validate
python evals/run_eval.py smoke
pytest -q
```

---

## 能力覆盖矩阵（2 上漏斗 + 11 / 11 已上线生命周期域）

- **已上线（Active · 11）**：**1. 产品/PRD** · **2. UI/UX 设计** · **3. 系统架构** · **4. 前端工程** · **5. 后端与并发** · **6. 数据与存储** · **7. AI/RAG 工程** · **8. 安全防线** · **9. 测试/测开** · **10. DevOps 与发布** · **11. 文档与知识治理**
- **规划中（Planned · 0）**：无

| 层级 / 领域 | Skill 入口 | 确定性门禁 / 运行时探针 |
|---|---|---|
| **上漏斗 · 系统排障** | `skills/systematic-debugging/` | `deliver_gate.py hook`（连续失败 2 次触发 `STOP_LOSS_TRIGGERED`） |
| **上漏斗 · 变更影响面** | `skills/change-impact/` | `deliver_gate.py hook`（高危路径注入 `CHANGE_IMPACT_HINT`） |
| **1. 产品与 PRD** | `skills/prd/` | `doc_gate.py --profile prd` · `handoff_gate.py` |
| **2. UI / UX 设计** | `skills/ux-design/` | `doc_gate.py --profile ux` · `ui_runtime_probe.py` |
| **3. 系统架构** | `skills/arch/` | `doc_gate.py --profile adr` · `handoff_gate.py` |
| **4. 前端工程** | `skills/frontend/` | `scripts/ui_gate.py`（14 条）· `scripts/ui_runtime_probe.py`（4 视口） |
| **5. 后端与并发** | `skills/backend/` | `scripts/be_gate.py`（17 条，Python/JS/TS/Go/Rust）· `scripts/contract_gate.py` |
| **6. 数据库与存储** | `skills/storage/` | `scripts/db_gate.py`（9 条含 RLS/`drop_all()`）· `scripts/l3b_runner.py`（SQLite 迁移回放 / `squawk`） |
| **7. AI / RAG 工程** | `skills/ai/` | `scripts/ai_gate.py`（8 条） |
| **8. 安全与 AppSec** | `skills/security/` | `scripts/sec_gate.py`（21 条含 Skill/agent 配置泄露审计）· `zizmor` · `semgrep` |
| **9. QA 与测试** | `skills/testing/` | `scripts/test_gate.py`（9 条防作弊静态门禁）· `deliver_gate.py --diff-base` |
| **10. DevOps 与发布** | `skills/release/` | `scripts/rel_gate.py`（8 条）· `hadolint` · `actionlint` · `/readyz` 探针 |
| **11. 文档与知识治理** | `skills/docs-*` | `scripts/doc_gate.py`（13 条 + `docs/failures.md` 失败台账） |

完整架构设计、ADR 与 v0.3 路线图见 [docs/INDEX.md](docs/INDEX.md)。
