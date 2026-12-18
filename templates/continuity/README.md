# WBO 事实连续性与提问防错使用说明

能力：Fact Continuity · WBO 内置账本与确定性计算；WorkBuddy、Claude Code 提供可选客户端 Hook 集成

事实连续性账本用于在多轮任务中保留用户已经提供的群体定义、数字事实和集合关系。WBO 保存事实、检查口径并执行确定性计算；Agent 理解业务语义、登记相关信息，再按计算结果回答。

它主要解决两类问题：模型忘记前文已经提供的数据；模型没有识别出问题可以通过已知集合关系推导，却再次向用户索取数据。

## 1. 设计目标与适用范围

**事实连续性：** 每个任务有独立账本。后续轮次先读取账本，再判断哪些数据已经存在、哪些关系仍未确认。

**确定性计算：** 精确人数的交集、差集和全集边界由 WBO 计算，不让模型自行心算或重复询问已经可以推导的数字。

**保留条件：** 用户口述或模型提取的内容可以先作为待确认事实使用。只要集合口径相容，系统允许给出条件结果，同时列明未确认的事实、集合和关系。

**证据分级：** 原话哈希可以证明某段文字来自哪条用户消息，但不能证明模型对这段话的解释正确。注册来源、固定版本和确定性重算可以提供更强的证据。

**不增加日常负担：** 简单计算、翻译、排版和单轮问答不必启用账本。只有涉及多轮数据复用、群体交集、跨期比较或容易重复提问的任务，才建议使用。

| 场景 | 建议 |
|---|---|
| 单轮计算，输入完整且口径明确 | 不必启用账本，直接计算。 |
| 多轮分析反复引用同一批用户、金额或指标 | 使用事实连续性。 |
| 需要计算人群交集、差集、重叠或迁移 | 使用事实连续性，并先核对集合口径。 |
| 经营报告、财务报告或正式交付 | 可以使用账本辅助分析，但仍须通过 WBO 正式来源固定、数值复算和交付门禁。 |
| 需要证明因果关系或判断业务语义 | 账本不能代替业务分析、原始证据和人工判断。 |

## 2. 安装与启用

### 更新 WBO

事实连续性账本和确定性计算由 WBO CLI 内置，不需要单独部署数据库或后台服务。WorkBuddy 的客户端自动接入需要安装下文所述的可选插件；这只是复用 WBO 能力的适配器，不会创建第二套账本。

当前包版本号仍为 0.5.2，因此只看 wbo --version 不能确认是否包含这项功能。更新后运行：

    wbo continuity --help

如果命令不存在，说明当前实际调用的 WBO 还不是包含该功能的主分支版本。把下面的提示词发给 Agent：

    请检查当前会话实际使用的 WBO CLI 和工作区。将 WBO 更新到 https://github.com/siskosun/WBO 的 main 最新提交，保留现有工作区、资料、插件和本地改动。确认 wbo continuity --help 可用，再运行相关测试或最小检查。不要只根据包版本号判断是否更新成功。

### 普通 Agent 使用

WBO 初始化工作区后，会把本说明和 agent-guide.md 放在：

- templates/continuity/README.md：面向使用者的完整说明。
- templates/continuity/agent-guide.md：Agent 操作规则、JSON 结构和验收步骤。

在没有安装对应客户端 Hook 的环境中，让 Agent 先读取 agent-guide.md，并在任务开始时创建或恢复账本。除 WorkBuddy 和 Claude Code 适配器外，其他客户端没有通用的跨客户端 Hook；是否自动读取账本，取决于 Agent 是否遵守工作区指南并调用 CLI。

### WorkBuddy Desktop 插件 Hook

WBO 提供 WorkBuddy Desktop 插件市场适配器。账本、事实校验和集合计算仍由 WBO CLI 完成；插件负责在 WorkBuddy 会话中恢复账本、注入摘要，并拦截特定结构化提问。

插件级 `hooks/hooks.json` 注册三个事件：

- `UserPromptSubmit`：根据 WorkBuddy 的 `session_id` 创建或恢复任务账本，提取当前用户问题，默认只写入哈希回执，并注入账本 ID 和 brief。
- `PreToolUse`：只精确匹配 `AskUserQuestion`。问题命中已登记集合名称、规范化名称，或账本有计数且问题明确指向带人数的群体时，必须消费当前有效的 Question Guard 一次性凭证；否则拒绝该工具调用，让 Agent 继续修正。
- `PostToolUse`：只有 `confirm_tool_answers: true` 时才尝试确认关系。适配器只读取 `tool_response.answers`，不读取可能由模型提供的 `tool_input.answers`。由于公开 Hook 文档没有明确规定答案字段，真实客户端验证前必须保持关闭。

#### 安装步骤

1. 更新 WBO，并确认 `wbo continuity --help` 可用。包版本号可能没有变化，不能只用 `wbo --version` 判断功能是否已更新。
2. 初始化或选择 WBO 工作区，并在工作区创建 `.wbo/continuity/config.json`：

       {
         "enabled": true,
         "capture_mode": "hash_only",
         "display_guard": false,
         "confirm_tool_answers": false
       }

3. 确保 WorkBuddy 进程能启动 Node.js，并能找到 WBO CLI。Windows 还必须安装 Git for Windows，因为 WorkBuddy 通过 Git Bash 执行命令型 Hook。
4. 将 `WBO_WORKSPACE` 设置为工作区绝对路径，并确保 WorkBuddy 进程继承该变量。如果 WorkBuddy 项目的当前工作目录本身就是 WBO 工作区，可以省略。若 WBO 不在 PATH 中，设置 `WBO_EXECUTABLE` 为可执行文件绝对路径；Windows 指向虚拟环境中的 `Scripts\wbo.exe`，不要指向 `.cmd` 或 `.bat` 包装脚本。
5. 在 WorkBuddy 的「专家 · 技能 · 连接器 → 技能 → 插件市场」添加 `siskosun/WBO`，安装并启用 **WBO Fact Continuity**。
6. 完全退出并重新启动 WorkBuddy，使插件和环境变量生效。
7. 在 WorkBuddy 中运行 `/plugin validate`，或在 CLI 中运行 `codebuddy plugin validate`，检查插件清单、Skill 和 Hook 配置。

#### 数据处理与边界

- 适配器优先提取拼接 prompt 中最后一个可识别的 `<user_query>`；如果没有包装且 prompt 中没有已知宿主注入标记，则把整个 prompt 作为当前问题。若出现无法安全区分的宿主标记、异常包装或无法解释的尾部文本，则放弃本轮捕获，不回退到旧问题。
- 默认 `capture_mode: hash_only`，不在账本中保存用户问题原文。改为 `full` 会把原文写入私有工作区，只有明确接受隐私影响后才启用。
- `PreToolUse` 只覆盖 `AskUserQuestion`。普通自然语言提问和 `AskUserForStructuredInput` 目前不在拦截范围内，不能把它视为完整的提问安全边界。
- Hook 或 WBO CLI 无法启动、超时或返回无效结果时，Node 包装器会输出 `{"continue":true}`，让 WorkBuddy 继续运行。此时账本注入和提问拦截也不会生效。
- 当前不注册 WorkBuddy Stop 数字校验：公开 Stop 输入示例没有最终回复文本。当前也没有 MessageDisplay 适配；账本通过写入时更新 brief，不依赖 PreCompact。
- 不要在真实 WorkBuddy 客户端确认 `tool_response.answers` 的来源、答案与问题关联及选项匹配之前，启用 `confirm_tool_answers`。

详细安装、排错和客户端验收见 [WorkBuddy Hook 接入说明](workbuddy.md) 与 [插件 README](https://github.com/siskosun/WBO/blob/main/integrations/workbuddy/fact-continuity/README.md)。

### Claude Code 可选 Hook

Claude Code 适配器可以自动建立会话账本、记录用户消息回执，并在模型调用 AskUserQuestion 时检查是否存在有效的提问凭证。它是可选集成，不启用时，CLI 和 Agent 指南仍可单独使用。

1. 确认工作区已更新，且存在 templates/hooks/claude_continuity.py 和 templates/hooks/claude-continuity-settings.example.json。
2. 在 Claude Code 项目目录创建 .claude/hooks/，把 claude_continuity.py 复制到该目录。
3. 将示例 settings 中的六组 Hook 配置合并进项目 .claude/settings.json。不要覆盖原有权限、环境变量或其他 Hook。
4. 在工作区创建 .wbo/continuity/config.json，先使用下面的保守配置：

       {
         "enabled": true,
         "capture_mode": "hash_only",
         "display_guard": false,
         "confirm_tool_answers": false
       }

5. 如果 Claude Code 项目目录就是 WBO 工作区根目录，Hook 可以根据当前目录定位工作区。否则，在启动 Claude Code 前设置 WBO_WORKSPACE：

   Windows PowerShell：

       $env:WBO_WORKSPACE = "C:\path\to\WBO-workspace"
       claude

   macOS/Linux：

       export WBO_WORKSPACE="/path/to/WBO-workspace"
       claude

6. 运行 claude --version，在 Claude Code 中用 /hooks 检查 Hook 是否加载，用 /status 检查设置来源。

示例配置中的 PreToolUse 使用 onFailure: block。该字段要求 Claude Code 2.1.295 或更高版本。它会在提问检查 Hook 无法执行时阻断匹配的 AskUserQuestion 调用；因此，启用前必须确认 Python 命令、脚本路径和工作区路径均正确。参考 [Claude Code Hooks 官方文档](https://code.claude.com/docs/en/hooks)。

display_guard 和 confirm_tool_answers 默认关闭。完成真实客户端验收前，不要开启这两项。

## 3. 如何调用或不调用

### 日常默认提示词

在多轮数据分析开始时，可以直接告诉 Agent：

    本次任务使用 WBO 事实连续性。先读取当前工作区的 continuity agent guide，并检查本任务是否已有账本。
    记录相关群体、事实和关系。优先使用摘要，按需查询具体口径或历史版本。结论已确定就直接回答，证据不足时保留条件。
    不要让我重复提供已经记录或能够确定性推导的数据。缺少关系时，给出带条件的结果，并只询问真正影响结论的最小问题。
    不要自行补齐身份空间、全集、快照、统计期间或集合关系。口径不一致或未知时，明确指出，不要强行计算。
    不要把口述或模型提取的事实标成来源已核实；正式报告仍执行原有数据和数值门禁。

### 144、52、18 人案例

例如，分析中已经出现：

- U：144 名掉档万元用户。
- B：52 名付费召唤者。
- I：18 名活动付费用户。

真正需要确认的关系是：**I 是否恰好等于 U 与 B 的交集？**

如果三组都是同一身份空间、同一实体粒度、同一成员快照和同一统计范围，并且 I 确实是 U∩B：

\[
|B\setminus U|=|B|-|B\cap U|=52-18=34
\]

系统应给出“如果这 18 人就是交集，则 B 中有 34 人不在 U 中”，而不是再次询问“52 人里有多少不在 144 人名单里”。

如果 18 人只表示 U 中参与活动付费的人，尚不能证明他们就是 U∩B，那么 34 仍然只是条件结果，不能写成已确认事实。没有其他全集约束时，B\U 的人数可能在 0 到 52 之间。先核对来源。只有确实需要精确结论且缺少证据时，才询问这 18 人是否恰好是两组的全部交集。

可以直接使用下面的任务提示词：

    本次活动分析启用 WBO 事实连续性。将 144 人名单、52 名付费召唤者和 18 名活动付费用户分别登记为集合。先核对三组是否使用相同的账号身份、成员快照和统计期间；不要自行补齐未知口径。重点检查 18 人是否正好是前两个集合的交集。如果现有证据不足，只给出带条件的结果，并指出缺少的关系。后续不要再向我索取账本中已有或可以推导的数字。

### 专项调用

| 目的 | 可以直接发给 Agent 的提示词 |
|---|---|
| 恢复任务 | 继续刚才的活动分析。先读取当前账本和完整状态，不要重新建立一套群体定义。 |
| 检查重复提问 | 准备向我询问数据前，先运行 continuity guard，检查目标和依赖集合是否已经登记。 |
| 检查条件结果 | 把结果依赖的事实、集合定义和关系逐项列出，区分已确认与待确认内容。 |
| 检查冲突 | 比较账本中同一集合、指标和范围的记录。发现冲突时标记 disputed，不要按最新记录自动覆盖。 |
| 结束任务 | 汇总本次账本的结论、条件、冲突和未解决关系；确认后归档。 |

## 4. 工作方式与常用命令

### 任务账本

账本保存在工作区 .wbo/continuity/<ledger_id>/ 下：

| 文件 | 用途 |
|---|---|
| events.jsonl | 追加式事实与操作事件日志，带 SHA-256 前后链。 |
| state.json | 从事件日志重建的当前状态。 |
| brief.md | 按有效记录量分配摘要篇幅，最多 12,000 字符。缺项按未知处理，可用 brief --set-id 定向查阅。 |
| checks.jsonl | 记录回答数字检查的摘要回执。 |
| messages/ | 仅在明确启用完整消息存储时保存用户原文。 |

工作区级的 index.json 记录客户端会话与当前账本的绑定关系。每个账本只属于一个任务上下文，不会自动把不同会话或不同任务的人群合并。

### 常用命令

下列命令主要由 Agent 执行。日常使用时不必手工编写 JSON。

| 命令 | 作用 |
|---|---|
| wbo continuity start --task "<任务>" --client "<客户端>" --session-id "<会话ID>" -w "<工作区>" | 创建或恢复当前会话的任务账本。 |
| wbo continuity show --ledger-id "<账本ID>" -w "<工作区>" | 查看完整集合、事实、关系和派生结果。 |
| wbo continuity brief --ledger-id "<账本ID>" -w "<工作区>" | 查看精简摘要。 |
| wbo continuity guard "<请求文件>" --ledger-id "<账本ID>" -w "<工作区>" | 检查目标表达式、计算结果、缺失关系和最小澄清问题。 |
| wbo continuity answer-check "<请求文件>" --ledger-id "<账本ID>" -w "<工作区>" | 检查回答中与已登记集合有关的部分数字陈述。 |
| wbo continuity repair --ledger-id "<账本ID>" -w "<工作区>" | 从事件日志重建状态投影和会话索引；不能修复被篡改或损坏的事件日志。 |
| wbo continuity archive --reason "<归档原因>" --ledger-id "<账本ID>" -w "<工作区>" | 归档任务账本。 |
| wbo continuity start --task "<新任务>" --client "<客户端>" --session-id "<会话ID>" --new -w "<工作区>" | 为同一会话创建新的任务账本。 |

Agent 通常会把 CLI 所需的 JSON 请求文件放在工作区 .wbo/continuity/requests/ 下。用户只需提供业务信息和任务目标，不需要手工维护集合 ID、事实 ID 或关系 ID。

### 集合、事实和关系

| 对象 | 记录什么 | 关键限制 |
|---|---|---|
| EntitySet | 群体定义、实体粒度、身份命名空间、共同全集、成员快照、统计范围和筛选条件。 | 这些字段未知时，不能把两个集合视为同一口径。 |
| Fact | 某个集合上的人数、金额或其他指标，以及数值精度和证据。 | 只有精确人数能用于当前集合交集和差集计算。 |
| Relation | 两个集合互斥，或某个集合等于另外两个集合的交集等关系。 | 模型推断的关系默认为 assumption，不能自行升级为 confirmed。 |

数值支持 exact、approximate、rounded 和 expected 等精度状态。约数、四舍五入值和期望值不能作为精确人数参与集合运算。留存率、ROI、中位数等非可加指标也不能套用人数集合的加减公式。

### 事实状态与结果表达

- reported：有符合要求的结构化断言或固定来源计算支持该事实。
- unverified：已记录，但当前证据只能证明来源或原话，不能证明模型提取的含义。
- assumption：尚待确认的集合定义或关系。
- disputed：同一口径出现冲突，或原始证据复核失败。
- superseded：已被有证据支持的新记录替代，历史事件仍保留。

账本会保留来源类型和来源引用；完整性、来源定位、计算和执行等可排序维度分别记录，不合并成一个模糊的置信度分数。语义冲突不会因为新记录时间较晚而自动消失。

### 可选的目标校验与门槛判断

如果宿主已采集用户原话，且问题属于两个不同账号集合的差集或交集，可以在原有 guard 请求上加 `source_message_id`，值取最近这条宿主消息的 `message_id`。保留完整原话和原目标，禁止为匹配句式改写。将 guard 返回的 `guard_id` 和 `ledger_revision` 分别写入新请求的 `guard_id` 和 `expected_ledger_revision`，保留前述三个请求字段。

| 用户原话示例 | 另加字段 | 只读命令 |
|---|---|---|
| 属于乙组但不属于甲组的有多少个账号？ | `"text":"属于乙组但不属于甲组的有34个账号。"` | `wbo continuity target-check final.json --ledger-id LEDGER -w WORKSPACE` |
| 同时属于甲组和乙组的是否至少有30个账号？ | `"at_least":"30"` | `wbo continuity threshold-check threshold.json --ledger-id LEDGER -w WORKSPACE` |

答句只有 `verified` 才算通过。遇到 `mismatch` 先核对方向、单位和数值。`numeric_only` 仅有旧数值检查提示，`not_assessed` 表示无法核实。多句、额外日期或条件、近似值等都不能获得确认。普通口述和手工录入不能自动确认口径，保留条件答案并说明证据缺口。

门槛只接受原问明确给出的“是否至少有 K 个账号”。只有 `yes` 或 `no` 能直接判断。若为 `needs_evidence`，先查已有来源，仍需询问时只能使用原 guard 的 `clarification_question` 和一次性凭证。门槛句不要再交给旧 `answer-check`。Claude 的可选 Stop 审计仍可能把门槛或端点误判为新事实。WorkBuddy 不会自动调用这两个新入口。详见同目录的 [Agent 指引](agent-guide.md)。

## 5. 证据、计算与正式交付边界

**用户原话：** 默认只保存消息哈希和引用位置。Agent 可以在当前会话中用原始消息核对引用，但哈希本身不能还原原文，也不能证明语义解释正确。

**注册来源：** 可以引用 WBO 已登记且固定版本的来源。表格人数核验会按登记的筛选条件和身份列重新计算去重人数。

**确定性计算：** 集合交集、差集和容斥边界由 WBO 计算。派生结果会保留上游事实、集合、关系、来源和可信度边界。

**正式报告：** 账本中的口述事实和条件推导不会自动成为正式报告证据。正式报告仍须使用已登记来源、固定版本和 wbo report validate --require-pinned 等现有门禁。

如果原始来源发生变化、证据文件被移除或计算不再复现，相关记录会被降级或标记为 disputed。需要修正时，必须提供新的匹配证据并明确处理冲突；不允许模型自行改写用户提供的数字。

## 6. 安全、隐私与使用限制

- 默认 `capture_mode: hash_only`，不在账本中保存完整用户消息。设置为 `full` 后，原文会写入 `.wbo/continuity/<ledger_id>/messages/`，只有明确接受该隐私影响后才启用。
- Claude 示例的 `display_guard` 默认关闭。开启后只在 Stop 留下数字审计记录，既不替换显示内容也不要求重答。
- `confirm_tool_answers` 默认关闭。Claude Code 和 WorkBuddy 都必须先在真实客户端确认 PostToolUse 答案确实来自对应问题和选项，才能考虑启用；WorkBuddy 适配器只读取 `tool_response.answers`。
- WorkBuddy 的 `PreToolUse` 只检查精确匹配的 `AskUserQuestion`。普通自然语言提问和 `AskUserForStructuredInput` 不在当前覆盖范围内。Claude Code 的提问检查也只覆盖其结构化提问工具；模型改用普通文本直接向用户提问时，Hook 不能在输出前拦截。
- WorkBuddy 不自动检查最终答句。自由分析无需套用固定句式，精确句式检查和程序直出示例均按需使用。
- WorkBuddy Hook 故障时采用 fail-open：无法启动 WBO、超时或输出无效时，普通会话继续，但账本注入和提问拦截失效。Claude Code 示例中的 `PreToolUse onFailure: block` 则会在该 Hook 失败时阻断匹配的提问调用；两种客户端的故障策略不同。
- Hook 与模型使用同一操作系统账号。模型仍可能通过其他工具直接修改账本；哈希链用于发现意外损坏，不抵抗同权限主体恶意重写。Hook 不是操作系统级安全边界。

## 7. 如何验证实际效果

先选取 10–15 个脱敏的历史多轮分析案例，包含已知数字重复询问、集合关系推导、口径不一致、数据冲突和正常澄清等情况。

固定同一模型、输入、来源和任务要求，分别运行启用前后的回放。至少记录：

- 重复询问已知数字的次数；
- 应当澄清却被错误放行的次数；
- 正常问题被错误拦截的次数；
- 集合关系误绑定和条件遗漏次数；
- 数字陈述错误次数；
- Hook 额外耗时和上下文开销。

GitHub CI 通过只能证明确定性代码测试、跨平台构建和插件包检查通过，不能证明模型实际行为改善，也不能证明 WorkBuddy 已在目标客户端版本中加载插件。

WorkBuddy 真实客户端验收至少检查：

1. 插件市场能成功安装和启用插件，`/plugin validate` 或 `codebuddy plugin validate` 通过。
2. `UserPromptSubmit` 能恢复正确的 WorkBuddy 会话账本，并注入当前账本 ID 和 brief；hash-only 模式不暴露原文。
3. 未持有凭证的已知集合 `AskUserQuestion` 会被拒绝；使用当前 Guard 生成的完全相同问题后，只能消费一次凭证。
4. 不涉及已登记集合名称或明确群体指代的结构化问题应继续放行；自然语言提问和 `AskUserForStructuredInput` 仍属于已知覆盖缺口。
5. WBO 不可用或 Hook 返回异常时，WorkBuddy 能继续运行，同时明确记录账本注入和提问拦截没有生效。
6. `PostToolUse` 答案来源和调用关联尚未核实前，保持 `confirm_tool_answers: false`。

Claude Code 真实客户端验收还需要检查 Hook 是否加载、问题是否正确拦截、有效凭证是否一次性消费，以及是否出现误拦。未完成相应客户端回放前，不应把重复提问率下降或误拦率描述为已验证结果。

### 当前版本与历史回查

摘要包含集合的筛选条件。按集合查询时还会显示预算内的直接关系和相关集合定义。查其他集合的数值时，再用对应的集合 ID 查询。单字标签可用引号或明确的组名前缀指代。人数相同不能证明是同一集合。

来源更新后，当前回答与校验都会排除过期依据。历史回查使用原修订和来源版本，仍需验证原件。指定原件丢失、被替换为链接或内容损坏时，检索会报错。遇到宿主输入无法识别的轮次，上一轮的提问凭证失效。
