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
