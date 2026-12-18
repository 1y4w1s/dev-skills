---
doc_type: architecture
status: active
lang: zh-CN
source_files:
  - skills/router/SKILL.md
  - skills/systematic-debugging/SKILL.md
  - skills/change-impact/SKILL.md
  - skills/decision-forge/SKILL.md
  - skills/prd/SKILL.md
  - skills/ux-design/SKILL.md
  - skills/arch/SKILL.md
  - skills/frontend/SKILL.md
  - skills/backend/SKILL.md
  - skills/security/SKILL.md
  - skills/docs-init/SKILL.md
  - skills/docs-orchestrator/SKILL.md
  - skills/docs-worker/SKILL.md
  - skills/docs-reviewer/SKILL.md
  - skills/docs-audit/SKILL.md
  - scripts/repo_index.py
  - scripts/doc_gate.py
  - scripts/ui_gate.py
  - scripts/ui_runtime_probe.py
  - scripts/be_gate.py
  - scripts/contract_gate.py
  - skills/storage/SKILL.md
  - skills/testing/SKILL.md
  - skills/ai/SKILL.md
  - scripts/db_gate.py
  - scripts/test_gate.py
  - skills/release/SKILL.md
  - scripts/ai_gate.py
  - scripts/rel_gate.py
  - scripts/sec_gate.py
  - scripts/native_lint.py
  - scripts/handoff_gate.py
  - scripts/deliver_gate.py
  - scripts/l3b_runner.py
  - scripts/mutation_probe.py
  - evals/run_eval.py
  - evals/tasks.json
  - locales/zh-CN.json
  - locales/en.json
---

# 系统架构、自动路由与防幻觉边界总览

> updated 2026-12-17 · v0.9.0

## 1. 项目一句话定位
`dev-skills` 是一套按 11 个软件工程领域模块化演进的自动路由 Agent Skills 集合包与零依赖 Python 确定性质量门禁，遵循 [Skill 4 层微架构规范](skill-micro-architecture.md)（写前 L1 `SKILL.md` 仅承载高杠杆结构/品味/权衡先验，机械检查全量下沉至 L3a/L3b 门禁与 `vibecheck` 写后反馈），通过渐进加载、写审分离与分层验证防止 AI 幻觉、规则互搏与文档/UI 漂移。

## 2. 当前已上线模块与职责边界
| 路径 | 职责 | 边界约束 |
|---|---|---|
| `skills/router/SKILL.md` | 总自动路由器：映射上漏斗（`systematic-debugging`/`change-impact`/`legacy-refactor`/`rigor-audit`/`decision-forge`）、11 个领域与 `docs-*` 五入口子路由；直接按需读取 `SKILL.md`（仅在具体需要时懒加载 `references/*.md`，纯查询不加载），负责 `Diagnose & Guide`、`Pushback` 纠偏、停止条件与证据纪律、统一 `deliver_gate.py check` 入口与 3 行诚实结案（写审分离仅限 `Production`/`--review`） | 严格 `<= 80` 行、`<= 4500` 字符；`planned` 域显式提示缺口，不虚构规则 |
| `skills/systematic-debugging/SKILL.md` & `references/` | 上漏斗排障流程：最小复现优先（先核对原始日志/载荷与精确码点）、最多 2 个有证据根因假设、2 次失败强制止损、防回归测试与分级验证（单文件跑单测/语法检查，多文件或仓库改动跑 `deliver_gate`） | 仅在排障/回归/崩溃时触发，纯查询与绿地新功能旁路 |
| `skills/change-impact/SKILL.md` & `references/` | 上漏斗影响面流程：改前扫描 callers/消费端/持久化边界、组合激活多领域 `SKILL.md`、可逆直通与不可逆停下确认 | 仅在改共享符号/契约/Schema/跨模块时触发，孤立单文件新增旁路 |
| `skills/decision-forge/SKILL.md` & `references/` | 上漏斗认知与决策元工作流：4 标签证据纪律、5 条停止条件、盲决策与独立反驳、逆向导师 7 步闭环，并复用 `arch` 的 V0/V1/V2 演进门禁 | 仅在显式请求决策/反驳/导师模式时手动触发，常规开发零上下文开销 |
| `skills/prd/SKILL.md` & `references/` | 产品与 PRD 设计：前置追问防提前收口协议（`interview-grill.md`）、问题与 Non-Goals、多租户 RBAC 与业务键唯一性、`CAP-xx`、四负向列 `PRD-xx` 与 `L3C-PRD-01..05` | 存在未敲定阻塞项时持续提问、严禁提前收口意淫；不越权定义技术栈或表级单写入者 |
| `skills/ux-design/SKILL.md` & `references/` | UI/UX 设计决策：4 种 Surface Mode、Refinement/Redesign、OKLCH/WCAG、CJK 排版、真实视觉资产与反 AI 味 | 仅管设计决策，明确页面级零溢出与组件级横向滚动容器的边界 |
| `skills/arch/SKILL.md` & `references/` | 系统架构设计：技术栈 ADR（硬约束须举证出处与 Owner）、带出处/Owner 的 NFR 基线、C4 表级单写入者与 `CAP->C4` 覆盖、远程 `BND-xx` 清单、迁移对账/环境一致性/灾备与 `L3C-ARCH-01..05` | 强制零意淫与 `Open Questions` 门禁；超时重试仅限远程/异步边界 |
| `skills/frontend/SKILL.md` & `references/` | 前端工程实现：6 状态完备、URL-as-state、`AbortController` 竞态保护、频率分级动效物理、`tabular-nums`、脏数据容错与静态/L3c 边界区分 | 仅管工程执行与验证，遵守 `ux-design` 优先级栈，不重复声明视觉方向 |
| `skills/backend/SKILL.md` & `references/` | 后端与并发工程：3 档体量分流（Local/Single-Service/Multi-Tenant）+ 5 正交切片（减法与测试真实性、API/BOPLA/BOLA/精度、并发/锁/队列、外部 I/O/SSRF/流式/原子写、可运维与 `L3C-BE-01..06`） | AppSec/Crypto/CI-SupplyChain/MCP 边界归 `#8 security`（冲突经 `OQ-xx` 升级）；严禁个人项目过度工程 |
| `skills/security/SKILL.md` & `references/` | 安全防线与 AppSec：AI/Agent/MCP 信任边界、GitHub Actions/包供应链加固、SSRF/路径穿越/反序列化/注入/密码学-JWT-CORS 与 `L3C-SEC-01..06` | 与 `backend` 双加载配合；静态门禁仅覆盖语法/配置面，运行期间接提示注入与语义 BOLA 须经 L3c 独立审查披露 |
| `scripts/sec_gate.py` | 零依赖安全静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN` + `--strict-unknown`），校验 23 条 CI/CD、供应链、MCP、`settings.local.json` 泄露、Agent 弱白名单/黑名单兜底（Python AST + 可选 Tree-sitter JS/TS）与 AppSec 不变量，支持 `--fix` 确定性锚定修复 | 0 第三方依赖；支持 `--baseline` / `gate-ignore` 与 `self-test` |
| `skills/storage/SKILL.md` & `references/` | 数据与存储全生命周期规范：建模/类型/RLS、连接池/超时、零停机迁移/PITR 恢复演练、只读 Agent 隔离与 `L3C-DB-01..06` | 物理只读凭据与跨账号 PITR；`arch` 管表级单写入者，`security` 管凭据/SQLi |
| `skills/testing/SKILL.md` & `references/` | QA 与测试工程规范：业务不变量追溯、`BND-xx` 契约、AI 防作弊隔离、Diff 级变异测试、有状态性质/混沌测试、Hermetic 隔离与 `L3C-TEST-01..06` | 与 `prd`/`arch`/`storage`/`security` 联动；测试集只读防篡改 |
| `skills/ai/SKILL.md` & `references/` | AI/RAG 工程规范：Skip-RAG 阈值、混合检索与上下文检索、Pre-Retrieval ACL 过滤、蓝绿向量版本升级、Compaction 安全、有界 Agent 循环与 `L3C-AI-01..06` | 委托 `sec_gate.py` 处理通用安全、`storage` 处理数据库；策略强制外置于 LLM |
| `skills/release/SKILL.md` & `references/` | DevOps 与发布工程规范：SemVer 2.0.0、Keep a Changelog、SLSA v1.2/Sigstore、Argo Rollouts/OpenFeature、诚实 `/healthz` vs `/readyz`、跨 OS CI 矩阵与 `L3C-REL-01..06` | `security` 管 GHA SHA 钉死与供应链；`storage` 管迁移/PITR；`testing` 管混沌/测试集 |
| `scripts/rel_gate.py` | 零依赖 DevOps 与发布静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN`），校验 8 条镜像固定、exec 入口、Compose/K8s 就绪探针、发布工作流浅克隆/权限、CHANGELOG 与 `/readyz` 硬编码不变量 | 0 第三方依赖；真实金丝雀 SLO 收敛与跨 OS 运行归 `L3C-REL-01..06` |
| `scripts/ai_gate.py` | 零依赖 Python AST + JS/TS AI/RAG 静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN`），校验 8 条超时、token 上限、无界循环、裸 JSON 解析、Prompt 注入、向量库 ACL 过滤与 SDK 钉死不变量 | 0 第三方依赖；跨文件污点与 RAGAS 忠实度归 `L3C-AI-01..06` |
| `scripts/test_gate.py` | 零依赖 Python/JS/TS/Go/Rust 测试静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN`），校验 9 条空断言、永真断言、进程退出、无原因跳过（含 Go `t.Skip`/Rust `#[ignore]`）、`sleep` 等待、条件断言与环境泄漏不变量 | 0 第三方依赖；静态仅检形状与作弊特征，语义强度归变异测试与 L3c |
| `scripts/db_gate.py` | 零依赖 SQL/迁移/ORM 静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN`），校验 9 条破坏性 DDL、无 `WHERE` DML、`lock_timeout`、`CONCURRENTLY`、浮点金额、`SELECT *`、宽松 RLS 与非测试 `drop_all()` 不变量 | 0 第三方依赖；支持 `--baseline` / `gate-ignore` 与 `self-test` |
| `scripts/contract_gate.py` | 零依赖跨层契约漂移门禁（`.env.example`/`wrangler.toml` 声明对账、前后端 `/api/...` 路径对账） | 0 第三方依赖；接入 `deliver_gate` |
| `scripts/be_gate.py` | 零依赖 Python/JS/TS/Go/Rust 后端静态门禁（三态 `PASS`/`FAIL`/`UNKNOWN` + `--strict-unknown`），校验 17 条纯语法/安全/生产边界硬不变量（含 mock 导入、loopback 回退、静默异常兜底、认证 dev 旁路） | 0 第三方依赖；不猜业务语义，动态 `**kwargs` 标 `UNKNOWN` |
| `scripts/ui_gate.py` | 零依赖 Python 静态 UI 门禁（HTML/CSS/Tailwind/TSX/Vue），三态输出（`PASS` / `FAIL` / `UNKNOWN` + `--strict-unknown`），校验 19 条纯语法/结构硬不变量 | 0 第三方依赖；不靠类名或人类语言词典猜意图，语义项归 L3c 独立评审 |
| `scripts/ui_runtime_probe.py` | 四态可选 Playwright 实时 DOM 探针（`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`），覆盖桌面（1440×900）/半屏（820×900）/移动（375×812 / 320×568）/减弱动效、`.ui-waivers.json` 豁免登记、重复 ID 检查与 `--interact`/`--urls`/`--save`/`--compare` 模式 | 页面崩溃必报 `ERROR`（exit `1`）；缺浏览器显式 `SKIPPED_MISSING_RUNTIME` |
| `scripts/repo_index.py` | Tier 1 共享增量仓库索引器（Python AST + JS/TS + Go/Rust/Java 符号、调用边、`authz`/`io` 助手与 SHA256/mtime 缓存） | 零依赖标准库（可选 `tree-sitter` 加速），供 `doc_gate`/`sec_gate`/`be_gate` 共享 |
| `scripts/doc_gate.py` | 零依赖 Python 确定性文档门禁 CLI（`check`、`affected`、`record-failure` + `--max-retries` 熔断与单写入者台账），校验 14 条结构与元数据不变量 | 支持 `--profile`、`--frontmatter-mode`、`--tracked-only`、`--ignore-link-prefix`、`--allow-external-links`（默认拦截仓库外链接）同步校验链接与 `source_files`、`status` 白名单与大小写不敏感占位符检查；`affected` 自动跳过 `/done/` 与已归档/完成文档 |
| `scripts/native_lint.py` | 多语言原生 Linter 聚合器（`ruff`、`tsc --noEmit`、`go vet`、`cargo clippy`） | 缺失运行时显式报 `SKIPPED_MISSING_RUNTIME`（`--require-runtime` 退出码 `3`），不静默跳过 |
| `scripts/handoff_gate.py` | 跨阶段 `PRD -> Arch -> Impl`（`--impl`、`--manifest`、`--test`）契约与过期门禁（`check`、`stamp`、`self-test`） | 校验 `CAP-xx` / `BND-xx` / `INV-xx` 边界断言、`SIGNOFF`/`OQ-xx` 阻塞项及 `stamp` SHA256 清单新鲜度；支持 `--baseline` 抑制历史债务（旧版缺失新增字段清单降级 `warning`） |
| `scripts/l3b_runner.py` | Tier 1 可插拔 L3b 专业引擎与运行时沙箱探针（`semgrep`/`squawk`/`zizmor`/`actionlint`/`hadolint` 探测 + 零依赖 SQLite 迁移升级回放与 `/readyz` HTTP 故障注入探针） | 保持零强制第三方依赖；缺外部二进制显式报 `SKIPPED_MISSING_RUNTIME`（`--require-runtime` 退出码 `3`） |
| `scripts/mutation_probe.py` | 零依赖隔离沙盒 Python AST 变异测试探针（`--diff-base` 推导改动文件，接入 `deliver_gate --tier heavy --mutation-test-cmd`） | 在 `copytree` 隔离副本中执行测试，不污染原工作区 |
| `scripts/semantic_providers.py` | 可选多语言语义 Provider 桥接（`go/types`、`tsc`、`pyright` + `symtable` 闭包污点兜底） | 缺失外部工具时按 `.dev-skills.json` 策略降级或 `--strict-semantic` 阻断 |
| `scripts/runtime_sql_probe.py` | 运行时 SQL N+1 探针（1-vs-N 行数对比查询计数） | 零第三方依赖标准库实现 |
| `scripts/verified_autofix.py` | 确定性安全自动修复引擎（接入 `deliver_gate.py check --fix`） | 仅修复无歧义安全项并校验语法 |
| `scripts/deliver_daemon.py` | 本地增量守护进程（mtime 指纹缓存 + `127.0.0.1` HTTP IPC，接入 `deliver_gate.py serve` / `--daemon-port`） | 守护进程未运行或连接失败时自动回退本地全量扫描 |
| `scripts/deliver_gate.py` | 统一交付卡口（实现 `CAP-01`、`CAP-02`、`CAP-03`、`CAP-04`、`CAP-05`、`BND-01`）：编排 `doc_gate`/`ui_gate`/`be_gate`/`sec_gate`/`handoff_gate` 与 `Stop`/`PreToolUse`/`SessionStart`/`UserPromptSubmit` Hook | 支持 `--exclude`、`--baseline`（含压制存量 `handoff_gate`/门禁历史债务）、防死循环、只读工具自动放行、用户输入约束自动锁存与压缩后重注，以及事件驱动 `SCENARIO_HINT` 注入 |
| `scripts/eval_corpus.py` | 外部开源仓并发评测与语料回归器（合成负样本、时间切片 CVE、双向蜕变测试、13 仓 `ThreadPoolExecutor`） | 支持 `--mode negatives/cve/metamorphic/external` |
| `evals/` | 35 条内部任务结构检查与离线评分器（`validate`、`prepare`、`grade`） | 覆盖 11 个活跃域与 3 个上漏斗工作流，零外网 API 依赖，对照组结构检查脚本 |
| `locales/*.json` | 多语言规则包（`zh-CN`、`en`），覆盖全部 127 条已声明静态门禁规则（13 条文档 + 24 条 UI + 22 条后端 + 24 条安全 + 12 条存储 + 9 条测试 + 9 条 AI/RAG + 9 条发布 + 5 条契约） | 单测强制校验双语键集合 100% 一致 |
| `skills/docs-*` | 文档治理套件（初始化、主控、写作、统一独立复审出口、全库只读体检），支持新文档预登记防孤儿死锁、完整 `status` 生命周期与轻量改动直通路径 | 写审分离，禁止 `docs-worker` 无源起草 PRD/ADR，审计模式严禁改文件 |

### 跨阶段边界契约
| ID | 边界范围 | 触发条件 | 阻断行为 | 不适用边界 |
|---|---|---|---|---|
| `BND-01` | 宿主 Hook stdin/stdout JSON 协议边界（`scripts/deliver_gate.py`） | `deliver_gate.py hook` 从非 TTY UTF-8 标准输入读取负载并执行门禁 | `PreToolUse` 非只读工具输出 `permissionDecision: deny`、`Stop` 输出 `decision: block`，均返回退出码 `2` | `Stop` 事件携带 `stop_hook_active=true` 或 `PreToolUse` 的 `READ_ONLY_TOOLS`（直接退出码 `0`） |

## 3. 11 领域建设状态与明确未实现范围（防幻觉声明）
- **当前已实现（11 / 11）**：`1. 产品/PRD（prd）`、`2. UI/UX 设计（ux）`、`3. 系统架构（arch）`、`4. 前端工程（frontend）`、`5. 后端与并发（backend）`、`6. 数据与存储（storage）`、`7. AI/RAG 工程（ai）`、`8. 安全防线（security）`、`9. 测试/测开（testing）`、`10. DevOps 与发布（release）`、`11. 技术文档与知识治理（docs）`。
- **当前尚未实现（0 / 11，均标记为 `planned`）**：无（全部 11 个领域已上线）。
- **明确非目标**：不包含需要联网 API Key 的主观打分器、不包含自动 `git commit`/`push`、不包含静态文档站构建链或 PyPI 发行包。

- Phase 2: `sec_gate` & `be_gate` consume `repo_index` (`authz_helpers` / `io_helpers`), `deliver_gate check --fix` unifies deterministic auto-fixes.
- Phase 3: `deliver_gate --tier heavy` runs `scripts/heavy_sandbox.py` (diff AST mutation probe, Postgres/SQLite migration replay, `/readyz` false-instrument check).
- Phase 4: `ui_runtime_probe` checks interactive accessible names & Tab focus rings; `ablation_bench.py` provides a 32-case cross-language ledger.
- Hardening: `deliver_gate` preserves dot-dir `--diff-base` prefixes, guarantees `unknowns` in JSON early-returns, unquotes/decodes non-ASCII & POSIX raw-byte git paths (`os.fsdecode`, out-of-range octal guard), fails closed on `l3b_runner` under `--fail-on critical`, and surfaces `PARTIAL_PASS` / `skipped_engines` across JSON, text, markdown summary, SARIF invocations (`executionSuccessful: true`), and `action.yml`; `l3b_runner` emits platform install hints on missing binaries; `heavy_sandbox` skips quoted/dollar-quoted/`E'...'` SQL literals (`v0.5.0`).
