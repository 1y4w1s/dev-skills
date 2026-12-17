---
doc_type: plan
status: active
lang: zh-CN
source_files:
  - scripts/deliver_gate.py
  - tests/test_deliver_gate.py
---

# v1 统一交付卡口（deliver_gate）PRD

> updated 2026-12-17 · v0.9.0

## 1. 目标与边界

为宿主 Agent 与 CI 提供单一入口，在提交或交付前串联文档、前端、后端与跨阶段契约门禁，消除“单门禁遗漏”与“只跑静态不报运行时缺失”的假绿风险。

### Non-Goals
- 不替代语言原生类型检查或全量单测套件（由 `native_lint.py` 与 `pytest` 负责）。
- 不自动修复代码或自动提交 Git。

## 2. 能力清单（Capabilities）

- **CAP-01**：统一 CLI 校验（`deliver_gate.py check`），按条件编排 `doc_gate`、`ui_gate`、`be_gate`、`sec_gate`，并在显式传参时联动 `handoff_gate`、`ui_runtime_probe` 与 `vibecheck`（语义别名去重 + `fix_prompt` 透传），支持 `--exclude` 排除刻意保留的负向夹具。
- **CAP-02**：宿主 Hook 协议（`deliver_gate.py hook`），解析 `Stop` / `PreToolUse` / `SessionStart` / `UserPromptSubmit` 标准输入 JSON，防死循环（`stop_hook_active`）、自动放行只读工具（`Read`/`Glob`/`Grep` 等），并自动锁存用户约束、压缩后重注及按情景注入 `SCENARIO_HINT`。
- **CAP-03**：增量 Diff、跨层契约与多格式输出（`--diff-base`、`--profile auto/lite/standard/strict`、`--fail-on critical`、`contract_gate`、`--baseline` / `--no-baseline`、`--format text|json|sarif|markdown|agent`，其中 `agent` 模式输出稳定排序的 Top 5 阻断项、`Fix:` 锚点与剩余分类计数摘要）。
- **CAP-04**：本地增量守护进程（`deliver_gate.py serve` / `--daemon-port`），复用 `ScanContext` 与 `RepoIndex` 缓存。
- **CAP-05**：分层运行时与外部引擎聚合（`--tier fast/full`、`l3b_runner`、`--require-runtime`、`--allow-skipped-engines`）。

## 3. 负向约束与门禁契约

| ID | 触发条件 | 阻断行为 | 不适用边界 |
|---|---|---|---|
| PRD-01 | 任一底层门禁返回 `FAIL` 或严格模式下返回 `UNKNOWN` | `check` 退出码 `1`，`hook` 返回 `decision: block`（`Stop`）或 `permissionDecision: deny`（`PreToolUse`，退出码 `2`） | 命中 `--exclude` 前缀的负向夹具目录不计入阻断 |

## 4. 业务不变量与跨角色签核（`INV-xx`）

| INV-ID | 规则域 | 触发条件 | 期望结果 | 负向边界 | 跨角色签核 |
|---|---|---|---|---|---|
| INV-01 | 门禁阻断与只读豁免 | `deliver_gate` 任一门禁失败或 `PreToolUse` 非只读工具违规 | `check` 退出码 `1`，`hook` 返回 `permissionDecision: deny` 或 `decision: block` 且退出码 `2` | `READ_ONLY_TOOLS` 或 `stop_hook_active=true` 必须放行（退出码 `0`），不得误阻断 | Product + Eng (approved) |

## 5. Open Questions

| ID | 问题 | Status | 结论 |
|---|---|---|---|
| OQ-01 | `PreToolUse` Hook 是否拦截 `Read`/`Glob` 等只读工具？ | resolved | 不拦截，只读工具直接放行（退出码 `0`），仅阻断写入/执行类工具。 |

- `--tier heavy`: delegates heavy sandbox checks (`heavy_sandbox.py`) in addition to `l3b_runner`.
- `--diff-base` & `--allow-skipped-engines`: decodes non-ASCII, POSIX raw-byte (`os.fsdecode`), and dot-prefixed subdirectory paths, guarantees `unknowns` on all JSON returns, fails closed on `l3b_runner` under `--fail-on critical` unless allowed, and propagates `PARTIAL_PASS` / `skipped_engines` to JSON, text, summary, SARIF (`executionSuccessful: true`), and `action.yml` (`v0.5.0`).
