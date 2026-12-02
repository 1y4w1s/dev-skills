# 反面素材库（Anti-Patterns Catalog）

本页专门收录会污染 AI 上下文、诱发幻觉或导致文档漂移的反面写法。所有写作子智能体（`docs-worker`）动笔前必须核对本页，避免踩同类坑。

## AP-1：把现状文档写成“流水账”（Chronicle / Diary Log）
- **危害**：AI 读到一堆“第一天改了 A，后来发现不行又改成 B”的历史叙事，极易把已经废弃的旧方案当成当前实现。
- **反例（Bad）**：
  ```markdown
  ## 2026-11-27 修改记录
  今天我们修改了入口文件，一开始想用正则解析，后来发现不行又换成了 AST，接下来我们打算再加缓存。
  ```
- **正例（Good）**：直接写当前生效的实现与边界，历史推演另放 `decisions/` 或 `plans/`。
  ```markdown
  ## 当前实现
  入口解析由 `scripts/doc_gate.py:parse_frontmatter` 负责；当前不包含缓存层。
  ```

## AP-2：把“计划/想法”写成“已实现现状”（Hallucinated Capability）
- **危害**：后续会话的 AI 会直接调用根本不存在的命令或参数，引发连锁报错。
- **反例（Bad）**：在架构文档里写“支持一键同步到 Confluence 和自动提交 PR”，实际代码里根本没有相关函数。
- **正例（Good）**：现状文档只写经源码证实的能力，并单独设“明确未实现 / 非目标范围”小节划清边界；绿地设计文档（PRD/ADR）须在 frontmatter 标明 `status: draft` 或 `proposed`，且未确认前提统一隔离到 `## Open Questions`。

## AP-3：把主索引写成长篇百科（Bloated Index）
- **危害**：`docs/INDEX.md` 超过百行后，每次加载都浪费大量上下文，且正文与叶文档双份维护必然漂移。
- **正例（Good）**：`docs/INDEX.md` 每条只保留 `[标题](相对路径) — 一句话职责`，正文全部下沉到叶文档。

## AP-4：照抄大段源码替代架构说明（Code Dump）
- **危害**：代码一改文档立刻过期，且读者看不到模块间的依赖方向与约束。
- **正例（Good）**：用表格写清模块职责、输入输出契约和真实文件路径，不粘贴整段实现代码。

## AP-5：产生孤儿文档或无主元数据（Orphan / Unlinked Docs）
- **危害**：没挂进 `docs/INDEX.md` 且没写 `source_files` 的文档，新会话 AI 永远找不到，代码变更时也无法自动触发同步。
- **正例（Good）**：每篇叶文档必须在顶部声明 `doc_type`、`status`、`source_files`，并在 `docs/INDEX.md` 中登记。

## AP-6：门禁单文件/编码缺守卫导致假绿或 JSON 断链
- **危害**：门禁只对目录分支做空集/后缀检查，单文件传 `.ts`/`.md` 时静默返回 `PASS`；`read_text(encoding="utf-8")` 遇 GBK 等非 UTF-8 文件直接抛 traceback，导致上游消费 `--format json` 的流水线崩成 `JSONDecodeError`。
- **正例（Good）**：单文件与目录分支共用扩展名守卫（不支持后缀返回 `UNKNOWN`），文件读取统一经 `_read_text_safely()` 收口为合法 JSON + `*_DECODE_ERROR`。

## AP-7：门禁阈值与 Skill 规范互斥，或依赖未文档化的私有选择器
- **危害**：`SKILL.md` 允许的例外（如内联 `36×36px` 控件）被探针一刀切 `44px` 判红，或探针依赖文档里从未提及的私有选择器（如 `data-numeric`）导致规则永远零命中假绿。
- **正例（Good）**：门禁阈值、豁免属性（如 `data-compact-target`）与目标选择器必须双向写进对应 `SKILL.md`/reference，确保按规范写出的页面能稳定通过门禁。

## AP-8：只卡行数不卡总字符数的装饰性预算
- **危害**：仅检查 `splitlines() <= 150` 时，单行塞满 400+ 字符即可绕过体积限制，导致单个 reference 膨胀到上万字符。
- **正例（Good）**：体积预算同时约束行数与总字符数上限，超限切片及时按职责拆分。

## AP-9：跨 Skill 路由指向空位（`planned` 域）或缺失交叠仲裁
- **危害**：把冲突升级或主责边界指派给尚未上线的 `planned` 域（如 `#7 ai` / `#9 testing` / `#10 release`），或当业务域与 `docs` 域写同一路径时缺少仲裁规则，导致执行期无所适从。
- **正例（Good）**：未上线域必须写明“暂由何活跃域代管及上线移交条件”；`skills/router/SKILL.md` 对所有路径重叠给出明确优先级。

## AP-10：Mock 替代真实执行与路径类型混淆
- **危害**：探针单测全程 Mock 页面对象导致真实 `DOM_AUDIT_JS` 未被回归；`source_files` 只查 `.exists()` 放行目录；`docs/INDEX.md` 目录链接未展开而误报孤儿。
- **正例（Good）**：关键脚本逻辑保留真实运行或 `--self-test` 负控回归，文件引用严格校验 `is_file()`，索引链接正确展开目录下文档。

## AP-11：Baseline 指纹去重吞并同文件新增同型违规（False Green on Repeat Violations）
- **危害**：基线只存去重后的 `rule_id|file|detail` 集合，当文件已有 2 处相同违规并写入基线后，新增第 3 处相同违规会被同一指纹静默吞掉并返回 `PASS`。
- **正例（Good）**：基线记录每个指纹的出现次数（`counts`），过滤时按配额逐条扣减，超额的新增违规必须立即 `FAIL`。

## AP-12：`--write-baseline` 在 `ERROR` / 错路径上铸出跨仓致盲基线
- **危害**：`--write-baseline` 在检查状态判定前无条件返回 `0` 且不绑定仓库根目录身份，导致拼错路径时把 `INDEX_MISSING` 写进基线并跨仓误压真实缺口。
- **正例（Good）**：`--write-baseline` 严格 Fail-Closed（`ERROR` 退出 `2`、`--strict-unknown` 下 `UNKNOWN` 退出 `1`），并在基线 JSON 中绑定 `root` 标识，加载时校验不匹配即报错。

## AP-13：运行时探针遇 `backgroundImage` 静默跳过对比度检测
- **危害**：`resolveBg` 遇到渐变或背景图返回 `null` 后直接 `continue` 且无计数上报，导致渐变底上的低对比度文字静默返回 `PASS`。
- **正例（Good）**：显式累计并输出 `skipped_contrast_count`，让人工或 L3c 复审知道有多少文本节点未能静态解析背景。
