---
doc_type: reference
status: active
lang: zh-CN
source_files:
  - scripts/sec_gate.py
  - scripts/ui_gate.py
  - scripts/be_gate.py
  - scripts/doc_gate.py
  - scripts/deliver_gate.py
---

# 5 域全局深度审计复盘（v2 `603866f`）

Status: amended 2026-12-02

- **Start time**: 2026-12-02T08:57+08:00
- **Initial purpose**: 对 `dev-skills` 在 `603866f` / `52049ec` 状态下按安全、前端/UX、后端/架构/PRD/门禁底座、路由/文档/双语、评测/CI 五个维度进行只读极限拷打，定位剩余 P0/P1 缺陷与超一线代差。
- **Strategy**: 5 路只读专项审计并行核查 `skills/`、`scripts/`、`evals/`、`tests/`、`docs/`、`locales/` 与 `.github/workflows/ci.yml`。
- **Checklist**:
  1. 安全域（`skills/security/`、`scripts/sec_gate.py`、`tests/test_sec_gate.py`）
  2. 前端与 UX 域（`skills/frontend/`、`skills/ux-design/`、`scripts/ui_gate.py`、`scripts/ui_runtime_probe.py`）
  3. 后端、架构、PRD 与门禁底座（`scripts/be_gate.py`、`doc_gate.py`、`handoff_gate.py`、`deliver_gate.py`、`native_lint.py`）
  4. 路由、规划域、文档与双语（`skills/router/SKILL.md`、`docs/`、`locales/`、`tests/test_routing.py`）
  5. 评测、CI 与大仓扩展性（`evals/`、`.github/workflows/ci.yml`、`tests/`）

## Result

当前系统呈“理念超一线、局部门禁一线、解析底座与全局联动仍在 1.5 代”状态，共确认以下系统性硬伤：

### 1. 安全域（`sec_gate.py` / `skills/security/`）
- **P0 · `ipaddress.ip_address(u)` 空调用放行**（`scripts/sec_gate.py:278-284, 478-487`）：未校验 `.is_private`/`.is_loopback`/`.is_link_local`/`.is_global` 及 `raise`，调用自身不拦截内网 IP。
- **P0 · `ClassDef` 作用域断裂与校验后重赋值绕过**（`scripts/sec_gate.py:317, 453-527`）：类方法内校验失效且 `urlparse` 整类污染；`ip_address(u); u = evil; requests.get(u, allow_redirects=False)` 仅按行号比较被放行。
- **P0 · 多跳污点与扁平作用域缺失**：`q2 = q; cur.execute(q2)` 断链；函数内 `s = True; subprocess.run(cmd, shell=s)` 漏报；`urllib3.PoolManager`、`http.client`、`zipfile.extract` 盲区。
- **P0 · JS/TS 正则底座脆弱**（`scripts/sec_gate.py:999-1157`）：`AbortSignal.timeout(5000)` 截断导致 SSRF/redirect 漏报或误报；模板字符串 `${...}` 被抹除导致 `${eval(x)}` 漏报；`axios.create`、JS SQLi、双引号/多行 `jwt.verify` 未覆盖。
- **P0 · GHA `workflow_run`、Heredoc `$GITHUB_ENV` 与空转 `pyproject.toml`**：`workflow_run` 未检；heredoc 写入 `$GITHUB_ENV` 未检查；`pyproject.toml` 匹配扩展名但 `_scan_other_text` 无解析逻辑。
- **P1 · 启发式正则误报**：`SECRET_NAME_RE` 误伤 `pass_rate`/`token_count`；JS `SIG_NAME_RE` 无词边界误杀 `design === other` / `signal === abort`。

### 2. 前端与 UX 域（`ui_gate.py` / `ui_runtime_probe.py`）
- **P0 · HTML 实体编码绕过**（`scripts/ui_gate.py:899, 1059-1072`）：`HTMLParser(convert_charrefs=False)` 放行 `href="&#106;avascript:alert(1)"`。
- **P0 · JSX 动态表达式与字符串括号截断**（`scripts/ui_gate.py:1264-1333`）：`className={cn(...)}` 压成 `{expr}` 逃逸；`onClick={() => log("x")}` 括号追踪易被字符串内花括号打断；TS 泛型 `<T extends Record<string, string>>` 搅乱标签解析；JSX `style={{...}}` 未扫描。
- **P1 · Tailwind v4 与 Variant 绕过**（`scripts/ui_gate.py:70-82, 527-537`）：`mt-(--gap)` 盲区；`hover:duration-0` 放行 base 态 `transition-all`；`@keyframes` reflow 与 `--doctrine` 跳过 `.tsx`/`.vue`。
- **P0/P1 · `ui_runtime_probe.py` 单帧静态与对比度盲区**：不交互（Tab/Modal/`:focus-visible` 盲区）；`linear-gradient` 使整棵子树跳过对比度且不失败；`desktop` 等 450ms 而 `mobile` 仅等 100ms。

### 3. 后端 / 架构 / PRD 与门禁底座
- **P0 · 核心后端/存储规则 0 覆盖**（`scripts/be_gate.py:14-21`）：N+1 循环 I/O、事务内远程调用、Check-Then-Act 竞态、BOLA 租户隔离、DDL `DROP TABLE`/缺 `lock_timeout`、OpenAPI 契约漂移均无门禁。
- **P0 · `be_gate.py` 全局扁平绑定与 JS `.fetch()` 误杀**（`scripts/be_gate.py:199-263, 775`）：跨函数同名变量污染；`fetch` 正则缺负向后顾误杀 `this.fetch()` / `repo.fetch()`；JS 侧仅覆盖 2/6 规则。
- **P0 · `doc_gate` 与 `handoff_gate` 形式主义/失配**：`--profile prd/adr` 仅子串存在检查；`handoff_gate` 期待 `Status` 列但 `prd` 模板无 `Status` 列导致静默放行。
- **P0/P1 · `deliver_gate` 割裂与 `native_lint` 环境脆弱**：`check` 模式不自动触发 `handoff_gate`/PRD profile/`native_lint`；`native_lint` 未查 `.venv`、Windows `.ps1` shim 触发 127 跳过、子目录 marker 在根目录执行。

### 4. 路由、文档、双语与评测/CI
- **P0 · `test_routing.py` 漏测 `security` 与 4 个 `docs-*` 子技能**（`tests/test_routing.py:55`）。
- **P1 · 4/11 规划域空洞与 SSoT 漂移**：`#7 ai`/`#9 testing`/`#10 release`/Observability 缺临时挂靠；`sec_gate --write-baseline` 违背 `AP-12`；`README` 与 ADR 漏记 `--profile` 等参数；`locales/*.json` 占位符仅认单语、`be_gate` 未完全本地化。
- **P0 · `rglob(\*\)` 性能悬崖**：`ui_gate.py` 与 `be_gate.py` 先遍历全树再过滤 `SKIP_DIRS`，4 万文件 `node_modules/` 会被全量扫描后丢弃。

- **Verification**: 5 路只读审计与仓库源码 `file:line` 对照确认。
- **Corroborating links**: [系统架构总览](../architecture/overview.md)、[反面素材库](../anti-patterns/catalog.md)、[v1 交付卡口 PRD](../plans/v1-deliver-gate-prd.md)。

## Decision
- **Action**: 已同步沉淀至长期记忆 `workflows/dev_skills_pitfalls`；后续按域分批修复 P0（优先解析器底座、作用域表、语义校验与 `os.walk` 剪枝）。


## Amendments
- 2026-12-02 · § 2 HTML 实体编码绕过：经 `9b0753e` 实测，`HTMLParser` 在属性解析时已将 `&#106;`/`&#x6a;` 解码为 `javascript:`，`ui_gate` 实测 exit 1 命中 4 条 `UI_JAVASCRIPT_HREF`，原条目为误报。
- 2026-12-02 · § 2 `--doctrine` 跳过 `.tsx`/`.vue`：实际 `ui_gate.py` 已覆盖 `.tsx`/`.vue` class-token 静态检查，仅 `@keyframes` reflow 漏报成立。
- 2026-12-02 · § 4 `test_routing.py` 与 `--write-baseline`：`routing_cases.json` 已包含 `security` 用例，真实缺口为 `active_dirs` 未纳入 `security` 与 4 个 `docs-*` 子技能（降级为 P2）；`sec_gate`/`ui_gate` `--write-baseline` 静默写出空基线提升为 P0。
- 2026-12-04 · 后续生命周期与文档联动收口：`doc_gate.find_affected_docs` 已排除 `/done/` 与 `archived`/`done`/`superseded` 文档以消除历史计划误报，`deliver_gate` 已在 `UserPromptSubmit`/`SessionStart` 增加用户约束自动锁存、压缩重注与 `SCENARIO_HINT` 情景触发。
- 2026-12-04 · 新增 `SEC_AGENT_WEAK_ALLOWLIST`（`scripts/sec_gate.py`），补充检测 Agent/MCP 仅黑名单兜底（`not in DENY_LIST`）、通配符白名单（`*`）与无分隔符/前导点 `.startswith()`/`.endswith()` 边界校验（已同步覆盖 Python 与可选 Tree-sitter JS/TS，并补齐 `--fix` 与 `git ls-files` 剪枝加速）。
- 2026-12-04 · Phase 1 落地：新增 `scripts/repo_index.py` 共享增量符号索引，并为 `doc_gate` 补齐 `DOC_BROKEN_SYMBOL_REF` 符号级漂移检查与 `--fix` 规则计数自动同步。

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.
- 2026-12-05 · `v0.5.0` 收口：`deliver_gate` 修复点号目录、非 ASCII 与 POSIX 原始字节（`os.fsdecode`）`--diff-base` 路径解码、JSON 早退 `unknowns` 一致性、`--fail-on critical` 下 `l3b_runner` fail-closed、`PARTIAL_PASS`/`skipped_engines` 贯通 SARIF（`executionSuccessful: true`）/summary/`action.yml`；`l3b_runner` 补充缺失引擎安装提示；`heavy_sandbox` 免除 SQL 引号/美元引号/`E'...'` 字面量内关键字误报；CI Windows 负控步改用 `shell: bash`。
