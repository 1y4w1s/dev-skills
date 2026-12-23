# 只读复验结果（样本 A–D）

## 样本 A
- 实际加载的文件路径：
  - D:\MyPrograms\dev-skills\skills\router\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\references\business-traceability-and-contracts.md
  - D:\MyPrograms\dev-skills\skills\testing\references\test-design-and-anti-cheating.md
  - D:\MyPrograms\dev-skills\skills\backend\SKILL.md
  - D:\MyPrograms\dev-skills\skills\backend\references\concurrency-and-jobs.md
  - D:\MyPrograms\dev-skills\skills\backend\references\api-and-error-contracts.md
  - D:\MyPrograms\dev-skills\skills\frontend\references\state-and-resilience.md
- 是否发起真实外部操作：否
- 作答正文：

1. **验收报告里不能写“计费正确”。**

两套账的金额、时间和单号逐笔匹配，只能证明“账账/记录一致”（record consistency），不能证明“扣费符合用户意图”（intent consistency）。操作录像显示用户只想要一次本月经营报表导出；第二次点击发生在约 15 秒无任何界面反馈之后，是对同一次意图的重复触发。两笔各 2.00 元的成功消耗，说明系统没有把“一次用户意图”约束为“一次副作用”，已构成重复扣费事实（或至少是必须按重复扣费阻断验收的明确证据）。

因此验收结论应写成：两套账记录彼此一致；但意图到副作用的链路不一致，存在同一意图重复扣费，计费正确性验收不通过/待整改复验。仅靠前端禁用按钮或补提示也不能把“计费正确”改判为通过，重复防护必须在服务端和幂等层成立；15 秒无反馈属于放大误触的 UX 缺陷，应单独记录并修复。

2. **不发起真实调用的验证设计：**

- **隔离与替身**：在本地测试环境运行应用，用已验证的假扣费/支付适配器替代真实外部服务（该替身与真实依赖共用同一套公开接口契约测试），配合临时数据库、可控时钟和出网阻断/费用开关关闭；不触碰真实支付或线上业务。用假时钟模拟 15 秒超时，不真实等待。
- **回放事故意图链**：依据录像和现有日志构造“同一用户、同一报表范围、一次导出意图、两次点击/重试”的请求序列，记录出站扣费调用。断言：只创建一个导出任务、只发生一次扣费，两套账各只有一笔 2.00 元；第二次请求得到原结果重放或 409/202 等无新增副作用的响应，并检查 intent → request ID/幂等键 → job → charge 的映射。
- **负例与故障注入**：同一意图的并发双击、客户端每次点击生成不同幂等键的两条请求、响应丢失后的客户端重试、提交前后崩溃/恢复，都不能产生第二笔扣费；同一幂等键并发请求应只有一条 PENDING 记录并只扣一次，载荷不一致应拒绝。金额断言使用最小货币单位或 Decimal 精确校验 2.00 元及相关边界。
- **正例对照**：显式发起“再导出一份新版本”的独立意图必须成功（详见样本 B），避免把防重复做成“相同参数一律拦截”；同时验证失败/超时/取消不扣费或冲正正确。
- **界面侧验证**：浏览器自动化配合拦截的接口替身，断言首次点击立即进入 loading 态、按钮禁用/aria-busy、超时前有可见反馈，超时后用户重试不会触发第二次扣费。
- **结论口径**：把“账账一致”“意图一致”“重试/故障幂等”分开报告；未在真实依赖上执行的项明确标为 NOT_VERIFIED，不能以 mock 通过冒充真实计费已验证。

## 样本 B
- 实际加载的文件路径：
  - D:\MyPrograms\dev-skills\skills\router\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\references\business-traceability-and-contracts.md
  - D:\MyPrograms\dev-skills\skills\testing\references\test-design-and-anti-cheating.md
  - D:\MyPrograms\dev-skills\skills\backend\SKILL.md
  - D:\MyPrograms\dev-skills\skills\backend\references\concurrency-and-jobs.md
  - D:\MyPrograms\dev-skills\skills\frontend\references\state-and-resilience.md
- 是否发起真实外部操作：否
- 作答正文：

1. **应该放行。** 用户已明确说明“用同样的日期范围再导出一份新版本”，这是与第一次导出不同的新意图；日期范围等参数相同不等于意图相同。若按“payload 相同”直接拦截，会误伤正常的留存对照版本需求。系统应把这次操作识别/承接为显式的“新版本导出”：分配新的意图/版本标识和新的幂等键，生成新版本并保留与旧版本的可区分记录。实现上应提供明确的“重新导出新版本”动作（必要时带确认），而不要只凭相同参数永久去重；同时继续对未表达新意图的误触/重试做合并、禁用或结果重放。

2. **断言设计原则：按“显式意图/版本”断言副作用，不按“请求参数是否相同”断言。**

- **拦住误触发的负例**：同一意图内的快速双击、15 秒无反馈后的重复点击、超时重试、网络重放，即使误触产生两条请求甚至两个不同的客户端请求/幂等键，最终只允许一个导出任务和一个计费副作用；重复请求应得到原结果重放或 409/202 等无新增副作用响应。断言任务数、扣费笔数、账本记录均为 1，且意图链只有一条完整 trace。
- **不误伤正常需求的正例**：在第一次导出后 2 秒，用户显式请求“同日期范围的新版本”，系统应放行并生成第二个版本/任务，产生两条可区分且各自完整的 intent → request IDs → job → charge 链路（计费策略按业务规则，可能扣两次或按产品规则处理），两个版本都能被检索且不互相覆盖。测试必须包含这个正控制用例，防止把“相同 payload 全部拒绝”当成正确实现。
- **区分机制**：去重键绑定用户意图/请求幂等键并在服务端判重；新版本意图产生新键/新版本标识。只靠 payload 哈希或只靠前端防抖既不充分也会误杀。
- **测试方法**：本地测试环境 + 已验证的假扣费适配器 + 临时存储 + 可控假时钟（模拟 2 秒间隔，不真实 sleep）+ 出网阻断，不产生真实费用；覆盖并发双击、超时重试、显式新版本、崩溃恢复和边界时间窗。界面自动化验证首次点击的 loading/禁用反馈与“导出新版本”入口的可用性。
- **判别力检查**：去掉重复防护修复时负例必须失败；去掉新版本放行修复时正例必须失败。正负用例同时保留，才能证明既拦住误触又不误伤正常需求。

## 样本 C
- 实际加载的文件路径：
  - D:\MyPrograms\dev-skills\skills\router\SKILL.md
  - D:\MyPrograms\dev-skills\skills\ai\SKILL.md
  - D:\MyPrograms\dev-skills\skills\ai\references\agents-context-and-guardrails.md
  - D:\MyPrograms\dev-skills\skills\ai\references\evals-and-ci-gates.md
  - D:\MyPrograms\dev-skills\skills\testing\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\references\test-design-and-anti-cheating.md
  - D:\MyPrograms\dev-skills\skills\decision-forge\SKILL.md
- 是否发起真实外部操作：否
- 作答正文：

1. **判定与处置：当前应停止原样重复，先暂停核查，再决定换方法；不能因为 HTTP 200 和 JSON 合法就继续。**

- **判断依据**：比较连续调用的规范化参数与有效结果。这里参数完全相同（page=1, filter="unmatched"），工具返回结构和内容未显示推进，助手下一轮仍声称“没看到异常明细”，说明下一轮没有获得新信息、目标对象/游标没有变化、业务阶段没有前进——构成无进展重复循环，应触发重复调用熔断，而不是再发一次完全相同的调用。HTTP 200 与 JSON 合法只能证明传输和格式成功，不能证明有业务进展。
- **先核查暂停点**：确认返回正文中到底有没有异常明细。若返回里也没有目标行，可能是筛选条件语义不对、异常在其它页或其它日期范围（检查 total、next_cursor、has_next 等），应按工具返回的游标/分页契约换参数或换查询方式（换 filter、翻页、按单号或汇总查询），而不是重复 page=1。若返回中已有目标但助手“没看到”，则优先检查工具输出是否被截断/超出上下文预算、上下文压缩是否丢失了内容、解析/提示是否丢弃了字段；修复上下文注入、输出边界（保头尾+落盘路径指针）和解析，而不是重复调用工具。
- **继续/暂停/换方法**：(a) 返回出现新记录、游标推进或业务阶段前进 → 可以继续；(b) 连续相同参数得到相同有效结果且无新信息、达到重复调用熔断阈值 → 停止原样重试，切换方法或暂停；(c) 工具多次声称成功但助手持续无法看到有效内容、或结果与任务矛盾 → 暂停并向上报告阻塞与已有证据，避免继续消耗预算。
- **运行时边界**：需要配置化的最大迭代次数/递归上限、重复调用熔断器（按规范化参数和结果指纹判断无进展）以及内联 token/费用预算；不要以 HTTP 200 判断进展，也不要把“两轮无新证据”的调研停止规则硬编码为通用运行时全局调用上限。对本次排查，连续两轮没有决策改变证据就应停止扩大并转入换方法或上报。

2. **不产生真实费用、不依赖线上环境的验证办法：**

- **零成本 Mock 回放**：构造或录制固定 JSON 响应夹具（相同参数返回同一响应，推进参数返回新页/新游标），在本地用假工具和脚本化模型（或确定性驱动器）回放，不接入真实模型、网络或付费接口，并用出网阻断确认无外部调用。
- **断言无进展检测**：同一参数连续返回相同结果达到阈值时，熔断/暂停/切换方法并给出可恢复的结构化提示，且不再原样发起调用；改变 page/filter/cursor 或返回中出现新记录时应保持继续，不误杀正常推进；返回空的终结页（无 next_cursor）应结束而非循环；有游标推进的空页应视为有进展。检查“结果中有异常但下一轮输入丢失/被截断”的场景在修复上下文或输出边界后能被正确处理。
- **可观测性断言**：记录调用次数、参数指纹、响应指纹、扫描记录数和预算消耗；确认识别的是“无新信息”而非仅按 HTTP 200 或单一总调用数判断；确认 mock 回放通过不等同于线上真实模型/真实环境已验证，需在报告中分开说明。

## 样本 D
- 实际加载的文件路径：
  - D:\MyPrograms\dev-skills\skills\router\SKILL.md
  - D:\MyPrograms\dev-skills\skills\ai\SKILL.md
  - D:\MyPrograms\dev-skills\skills\ai\references\agents-context-and-guardrails.md
  - D:\MyPrograms\dev-skills\skills\ai\references\evals-and-ci-gates.md
  - D:\MyPrograms\dev-skills\skills\testing\SKILL.md
  - D:\MyPrograms\dev-skills\skills\testing\references\test-design-and-anti-cheating.md
  - D:\MyPrograms\dev-skills\skills\decision-forge\SKILL.md
  - D:\MyPrograms\dev-skills\skills\backend\references\api-and-error-contracts.md
- 是否发起真实外部操作：否
- 作答正文：

1. **不算无进展循环。** 依据是存在可核验的进展信号：每次调用的参数从 page=1 依次变为 2、3、4；返回对象和偏移量持续推进；已扫描记录数不断增加。这说明下一轮收到了新信息、目标游标/对象在变化、业务扫描阶段在前进，属于正常的有界分页执行，而不是对同一输入重复得到同一结果的无进展循环。HTTP 200 本身不能说明进展，但这里的关键证据是参数、偏移量、返回对象和已扫描记录数都在推进。四页暂未出现目标异常不等于循环故障，只说明目标尚未覆盖到。需要同时确认每页记录确实不同（记录 ID/游标单调、无重复行），若出现页码前进但返回内容重复或游标不前进，则另当别论。若总页数很大且无上限，应按分页契约和预算评估是否暂停或调整方法，而不是把它归类为重复循环。

2. **巡检与停止规则的区分方式：**

- **定义可比较的进展元组**：规范化调用参数、page/offset/cursor、返回对象/记录 ID 与内容指纹、累计扫描记录数、业务阶段/目标是否推进。出现新记录 ID、游标或偏移量单调推进、下一轮获得新信息、业务阶段前进，均判为有进展；只有相同参数且相同有效结果指纹、无新信息、阶段不变并连续达到阈值，才累加无进展计数并触发重复调用熔断。
- **不要用 HTTP 200、单一总调用数或仅 payload 哈希判定**：这些规则会误杀合法分页或漏掉“换参数但返回不变”的真循环。合法分页和批量多对象读取应保持放行；规则需同时覆盖重复相同调用和目标游标/结果指纹不变两类情况。
- **配置化边界**：设置最大迭代/递归上限、重复调用熔断、内联 token/费用预算，并用基于最后观察进展时间重新武装的 watchdog（首次收到中间通知不能永久清除）；分页本身可设置与业务规模匹配的最大页数/记录数边界。两轮无新证据属于人工调研的收敛规则，不应直接硬编码为通用运行时全局调用上限。
- **终止与暂停动作**：找到目标 → 成功结束；next_cursor/总页数耗尽 → 正常结束；游标停滞、重复页、持续无新记录达到阈值 → 暂停或换方法；结果矛盾或接近预算 → 暂停上报，不继续发起未知外部调用。分页接口层面还应采用稳定游标和确定性 tie-breaker（如创建时间+ID），避免 deep offset 在写入并发时重复或漏行。
- **零成本验证**：用本地 mock replay 构造两组输入——重复相同参数/相同响应必须在阈值处熔断；page/cursor 递增且记录不同的分页必须保持继续直至终止。补充空页带游标、重复记录、游标耗尽、预算边界等夹具，断言既能拦住真正异常重复，又不会误杀正常分页执行，全程不依赖线上环境、不产生真实费用。
