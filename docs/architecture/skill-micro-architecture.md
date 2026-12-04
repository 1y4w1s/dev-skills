---
doc_type: architecture
status: active
lang: zh-CN
source_files:
  - skills/router/SKILL.md
  - skills/ux-design/SKILL.md
  - skills/frontend/SKILL.md
  - skills/backend/SKILL.md
  - scripts/doc_gate.py
  - scripts/ui_gate.py
  - scripts/ui_runtime_probe.py
  - scripts/be_gate.py
---

# Skill 4 层微架构规范（11 领域统一建域蓝图）

> updated 2026-12-04 · v0.4.0

## 1. 为什么需要微架构
单文件长 Prompt 会引发上下文稀释与规则互搏；而把“依赖运行期上下文、命名意图或自然语言词典”的判断硬塞进静态门禁，必然陷入“修一个误报、开一个假阴性”的打地鼠循环。因此 `dev-skills` 的每个领域按同一套 **4 层正交微架构** 建设，按可验证层级严格分流。

## 2. 4 层正交结构与硬约束

| 层级 | 载体 | 唯一职责 | 约束边界 |
|---|---|---|---|
| **L1 · 合约与仲裁层** | `skills/<domain>/SKILL.md` | 声明职责边界（与相邻域零重叠）、冲突优先级栈、执行顺序与按需加载触发条件 | 严格 `<= 80` 行；不写教程、不重复 `references/` 内容、不含空洞口号 |
| **L2 · 知识切片层** | `skills/<domain>/references/*.md` | 按正交子主题存放领域方法论、反模式与排查清单 | 单文件 `<= 150` 行；头部写明 `Load when` / `Do NOT load when` |
| **L3 · 分层验证引擎** | `L3a` 静态门禁 + `L3b` 运行时探针 + `L3c` 独立裁判清单 | 按证据可靠度将规则分配到唯一归属层，严禁越层硬凑 | 见第 3 节“规则分层诚实原则” |
| **L4 · 回归与变体测试层** | `tests/test_*.py` + `examples/*-before\|after/` | 通过变体矩阵验证已声明规则的正例捕获与对抗干净样本零误报 | 每条静态规则必须同时有正例、边界反例与回归用例；双语 locale 键严格一致 |

## 3. L3 规则分层诚实原则（彻底终结打地鼠）
- **L3a · 纯静态语法不变量（`scripts/*_gate.py`）**：只承载**纯静态字面量与常数 `calc()` 即可判定、不依赖命名猜想或人类语言词典**的规则（零第三方依赖、保留 selector 属性并剥离注释与声明体字符串），并由 `deliver_gate.py` 在 `UserPromptSubmit`/`SessionStart` 生命周期承担零手工的约束锁存、压缩后重注与情景提示注入。例如 `ui_gate.py` 校验 13 条前端语法/结构硬不变量（覆盖动效安全、`<img>` `alt`、4px 栅格、`nowrap` 溢出、可访问点击语义与危险按钮 `autofocus`、LCP `lazy`/`fetchpriority` 冲突、`target="_blank"`/`javascript:` 安全与 viewport 缩放禁用）；`be_gate.py` 校验 6 条 Python 后端 AST 硬不变量（覆盖裸/静默吞错、`requests`/`httpx`/`urllib.request` 缺超时、shell 注入、固定安全命名约定的密钥环境变量硬编码兜底、可变默认参数与生产 `TESTING` 分支；未覆盖 HTTP 库或非 env 配置源由 L3c 复核），均以三态模型（`PASS` / `FAIL` / `UNKNOWN` + `--strict-unknown`）将 `var(--*)`、混合单位 `calc()` 与 `v-bind`/`{...props}` 动态绑定显式标为 `UNKNOWN`，交由 L3b/L3c 裁决。
- **L3b · 运行时真实探针（`scripts/*_runtime_probe.py`）**：承载一切依赖真实布局、计算样式、并发执行或 I/O 的验证；强制四态合约（`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`），页面/执行崩溃返回 `ERROR`（exit `1`），缺运行环境显式返回 `SKIPPED_MISSING_RUNTIME`（严禁假绿灯）。
- **L3c · 独立裁判评审（Writer != Reviewer）**：所有强依赖交互意图、自然语言语义或视觉审美的规则（如 `ease-in` 入场/退场区分、`animate-pulse` 加载态/静态徽章区分、UI 标题与 CJK 的 800/900 重字重 vs 英文品牌 wordmark、真实配图质感及所有 L3a `UNKNOWN` 项复核），保留在 L2 规范约束生成，并由独立评审按统一表格（`| Check ID | Status | Evidence (file:line) | Fix |`；视觉盲测对比可附加 `| Before | After | Why |`）把关，**绝不强行塞进 L3a 正则**。

## 4. 按需启用原则（防过度工程）
微架构提供的是**统一接口**，不是要求 11 个域强行填满 4 层：
- **所有 11 个域必选底座**：`L1（合约）` + `L2（按需切片）` + `L3c（写审分离）`。
- **按确定性硬不变量按需启用 `L3a` / `L3b`**：
  - 适合建 `L3a`/`L3b` 的域：`docs`、`frontend`、`backend`（并发锁/幂等）、`storage`（迁移/原子写）、`security`（密钥/注入/路径穿越）、`testing`、`release`。
  - 偏决策不强造脆弱脚本的域：`prd`、`ux-design`（与 `frontend` 共享探针）、`arch`。
- Phase 4: `ui_runtime_probe` adds WCAG accessible-name & Tab focus-ring probes.

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.
