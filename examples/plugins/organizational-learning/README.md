# 组织知识与学习插件

WBO 插件 ID：organizational-learning  
插件版本：0.1.0  
最低 WBO 版本：0.5.1  
插件层级：department（可选安装，不是强制基线）

本插件将 Context Layer（任务上下文）与 Intellectual Debt（认知债务）合并为一个工作闭环：任务前选择必要的历史知识，交付前检查重要判断，任务后把经过验证的经验转化为可复用知识、Skill、Workflow 或确定性校验规则。

它不是新的知识库，也不负责自动管理员工。插件只提供声明式 Skill、Workflow 和模板，复用 WBO 工作区已有的知识检索、来源复核、经验沉淀、指标契约和交付校验能力。

## 1. 实现目标

1. **减少历史知识误用。** 只加载与当前任务有关、来源可追溯且适用条件明确的知识，避免把整个知识库塞进上下文。
2. **在交付前发现重要判断问题。** 检查证据、推理、关键假设、替代解释和结论失效条件。
3. **让已验证经验改善后续工作。** 将重复错误转化为指标契约、数据质量规则、Skill、Workflow 或回归案例，而不是只写成被动的错误记录。
4. **保留人的独立判断。** AI 负责准备材料和提出质询；重大判断由人审阅。系统记录不等于员工已经理解业务。
5. **控制使用成本。** 简单任务不运行完整流程；不建立新数据库、后台服务、全量索引或认知债务评分。

## 2. 设计思路与研究来源

### 概念来源

- [Confluence for 12/6/26 — Context Layer 与 Intellectual Debt](https://craai.substack.com/p/confluence-for-12626)：提供了上下文层和认知债务的概念起点。这是设计启发，不作为实证结论。

### 相关研究

- Gloaguen et al. (2026), [Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for Coding Agents?](https://openreview.net/forum?id=pLi3A8bscP), ICLR 2026 Workshop on Memory for LLM-Based Agentic Systems。研究发现，仓库级上下文文件在其代码任务评测中没有改善任务成功率，并使推理成本增加 20% 以上。适用范围是代码 Agent，不能直接外推到经营分析；本插件据此采用按需检索，而不是全量上下文。
- Qiu et al. (2026), [LifeMem: Enabling Lifelong Experience Reuse for LLM Agents](https://aclanthology.org/2026.emnlp-main.1024/), EMNLP 2026。研究从任务轨迹中按工作流程提炼可复用 Skill，并在 10 个环境、超过 13,000 项任务上评估。本插件借鉴“经验转化为方法”的方向，不复刻其 Agent 记忆服务。
- Tang et al. (2026), [From Memory to Skills: Evidence-Grounded Governance for Long-Horizon LLM Agents](https://aclanthology.org/2026.findings-emnlp.1637/), Findings of EMNLP 2026。研究强调可调用 Skill 应保留证据链接、适用边界、决策指导和验证规则。本插件据此要求候选规则附来源、适用条件和独立测试。
- Wiles et al. (2026), [Generative AI and the temporary upskilling of knowledge workers](https://doi.org/10.1038/s41562-026-02566-6), Nature Human Behaviour。487 名管理咨询顾问参与随机对照实验；研究没有发现 AI 辅助组在脱离 AI 后获得相应技术知识的证据。研究作者包括 BCG 与 OpenAI 相关人员，论文披露了相应机构关系。结果支持区分“借助 AI 完成任务”与“人获得知识”，但不能证明所有 AI 使用都会产生认知债务。
- Kewenig et al. (2026), [Metacognitive Scaffolds Create Productive Friction for AI-Assisted Knowledge Work](https://arxiv.org/abs/2610.30945), 预印本。297 名知识工作者、594 篇写作成果的实验发现，目标明确和任务拆解等思考支架改善了写作质量，并在短期迁移任务中保留部分效果；参与者同时觉得流程更费力。该研究尚属预印本，且任务是 AI 辅助写作。本插件只在重要任务中增加必要的思考环节，不将其强制用于日常工作。

### 从研究到实现的边界

这些研究支持的是设计方向，不是本插件在玩吧业务中已经有效的证明。尤其不能据此声称插件会自动提升员工能力、消除认知债务或保证经营结论正确。业务收益需要通过历史案例回放和真实任务对照验证。

## 3. 结构与运行方式

    organizational-learning/
    ├── plugin.yaml
    ├── README.md
    ├── .gitignore
    ├── metrics/
    │   └── README.md
    ├── skills/
    │   ├── context-prepare/
    │   │   └── SKILL.md
    │   ├── decision-challenge/
    │   │   └── SKILL.md
    │   └── learning-distill/
    │       └── SKILL.md
    ├── workflows/
    │   └── learning-cycle.yaml
    └── templates/
        ├── context-brief.md
        ├── decision-review.md
        ├── knowledge-record.md
        ├── rule-promotion.md
        └── replay-case.md

| 阶段 | 能力 | 作用 |
|---|---|---|
| 任务前 | context-prepare | 通过 WBO 现有检索机制选择相关知识 |
| 交付前 | decision-challenge | 审查重要结论、因果推断和替代解释 |
| 交付后 | learning-distill | 提炼候选知识和防错规则，保留验证状态 |

插件不新增 Manifest 索引。知识检索复用 wbo search、wbo query 和现有笔记元数据；来源状态通过 wbo review list 等现有机制核对。插件中的模板只规定记录结构，不取代 WBO 自动生成的知识笔记 frontmatter。

### 经验分流

| 经验 | 推荐落点 |
|---|---|
| 业务事实、历史判断、失败原因、未决问题 | WBO Wiki 笔记 |
| 可复用的分析方法与判断规则 | Skill 候选 |
| 有固定输入、步骤和验收点的流程 | Workflow 候选 |
| 能确定性检查的指标口径或数据问题 | 指标契约或数据质量规则候选 |
| 可重复的典型错误 | 回归测试案例 |

任何候选资产都不能因为 AI 提议就自动成为权威规则。至少应保留来源、适用条件、独立案例验证结果和人工确认记录。一次成功或失败不足以证明一条普遍规律。

## 4. 安装

### 前提

- WBO 0.5.1 或更高版本。
- 已初始化的私有 WBO workspace。
- 已安装并能调用 WBO CLI。
- 一个支持 Agent Skills、能够读取 WBO workspace 并执行其 CLI 的 AI 客户端。

### 将插件目录复制到独立位置

本目录保存在 WBO 仓库的示例插件区。WBO 插件开发规范要求实际插件目录位于 WBO 源码仓库和 workspace 之外。请先复制，不要直接从源码仓库内安装。

Windows PowerShell：

    $pluginSource = (Resolve-Path ".\examples\plugins\organizational-learning").Path
    $pluginDir = "C:\WBO-Plugins\organizational-learning"
    $workspace = "C:\Wanba-Workspace"

    New-Item -ItemType Directory -Force -Path (Split-Path $pluginDir) | Out-Null
    Copy-Item -Recurse -Path $pluginSource -Destination $pluginDir

    wbo plugin install $pluginDir -w $workspace
    wbo plugin check -w $workspace
    wbo workflows validate -w $workspace
    wbo validate -w $workspace

macOS / Linux：

    PLUGIN_DIR="$HOME/wbo-plugins/organizational-learning"
    WORKSPACE="$HOME/Wanba-Workspace"

    mkdir -p "$(dirname "$PLUGIN_DIR")"
    cp -R /path/to/WBO/examples/plugins/organizational-learning "$PLUGIN_DIR"

    wbo plugin install "$PLUGIN_DIR" -w "$WORKSPACE"
    wbo plugin check -w "$WORKSPACE"
    wbo workflows validate -w "$WORKSPACE"
    wbo validate -w "$WORKSPACE"

将路径替换为实际位置。安装后，WBO 会把插件复制到 workspace 的版本化快照中；原始插件目录只用于后续版本更新。

### 导出 Skill 到 AI 客户端

先预览：

    wbo skills export --auto --sync --include-plugins -w "<WORKSPACE>"

检查目标目录和差异后，再应用：

    wbo skills export --auto --sync --include-plugins --apply -w "<WORKSPACE>"

如果自动发现多个客户端目录，先通过 WBO_SKILLS_DIR 选择一个目标，或使用显式目标路径。客户端可能需要重新加载 Skill。

更新插件内容时，先修改独立插件目录中的文件并递增 plugin.yaml 的 version，再重新安装和验证。已安装的 id@version 快照不可原地修改。

## 5. 如何调用

### 单项调用

在已导出插件 Skill 的客户端中，按以下名称调用：

| Skill | 调用名称 | 适用时机 |
|---|---|---|
| 上下文准备 | wbo-organizational-learning-context-prepare | 重要任务开始前 |
| 判断质询 | wbo-organizational-learning-decision-challenge | 草稿形成、数据校验后，正式交付前 |
| 经验提炼 | wbo-organizational-learning-learning-distill | 任务完成后，确实产生了可复用经验时 |

示例指令：

- “调用 wbo-organizational-learning-context-prepare，为本次买量留存归因准备必要的历史口径和已知问题。”
- “调用 wbo-organizational-learning-decision-challenge，审查这份报告中会影响预算决策的结论。”
- “调用 wbo-organizational-learning-learning-distill，检查本次研究是否产生了值得沉淀的新方法或防错规则。”

### 完整工作流（L2）

对战略归因、核心产品改版评估、重大预算配置等高影响任务，可运行完整工作流：

    wbo run start "organizational-learning:learning-cycle.yaml" -i "task_brief=本次任务的目标、范围和交付要求" -w "<WORKSPACE>"

随后由 AI 客户端按 WBO 的 workflow-runner 规范执行步骤。工作流依次完成上下文准备、任务执行、交付前质询、人工审阅和经验提炼。

人工审批必须由人通过独立可信终端执行 wbo run approve；AI 不得代替人批准。工作流记录步骤和审批，不会自动执行外部业务操作，也不代替客户端生成 Word、PPT 或其他最终交付文件。

对于包含数值的经营报告，仍须使用现有数值校验、数据质量和证据校验机制。通过认知质询不等于通过数值校验；来源链接通过也不等于结论在语义上正确。

## 6. 何时调用，何时不调用

插件不具备自动识别所有用户任务并强制拦截的能力。是否调用由使用者或客户端工作流决定。不要为了“使用插件”而给每个任务增加步骤。

| 级别 | 任务示例 | 建议调用 |
|---|---|---|
| L0：常规任务 | 例行取数、已定义口径的周报、简单计算、格式转换 | 不运行本插件；使用已有数据与数值校验即可 |
| L1：专题任务 | 活动复盘、买量归因、用户行为变化分析 | 任务前调用上下文准备；重要结论在交付前调用判断质询；有新经验时再提炼 |
| L2：重大判断 | 战略推演、重大改版评估、大额预算或资源配置 | 运行完整 learning-cycle，保留人工审阅和经验沉淀 |

以下情况通常不调用或不运行完整流程：

- 用户只要求翻译、润色、改写、排版或总结当前提供的材料。
- 简单算术、格式转换或一次性操作，不依赖历史业务知识。
- 纯公开信息研究，且不需要结合公司内部业务背景。
- 任务没有重要判断，也没有值得复用的新经验。
- 任务紧急且完整流程会造成不成比例的延迟；可只执行最关键的已有校验。
- 插件未安装、workspace 不可访问或来源无法读取。此时应明确说明限制，不得声称已加载内部知识。

L0 不代表跳过已有的指标契约、数据质量和交付校验。它只表示不额外启动上下文学习与认知审查流程。

## 7. 使用规则与安全边界

1. **按需加载，不全量读取。** 先根据任务和指标检索，再阅读少量真正相关的记录。Top-K 排名只是发现线索，不是证据；不要机械限制为三条，也不要把所有检索结果塞进上下文。
2. **状态不等于真伪。** 来源版本一致不代表内容正确；待复核、失效或历史记录不得作为当前事实。发现冲突时保留冲突，不得静默选边。
3. **区分证据缺失类型。** 尚未检索到、无法获取、从未收集、与结论矛盾是不同情况，不得将信息缺失推断为故意隐瞒。
4. **只审查重要判断。** 聚焦可能改变决策的结论和最强替代解释，不要求逐句反驳，也不制造无意义的质疑。
5. **不自动晋升规则。** 新知识默认是草稿；Skill、Workflow、指标契约或数据质量规则必须经过独立案例验证和负责人确认。
6. **不自动修改权威资产。** 不得静默替换已有 Skill、Workflow、指标定义或历史结论。先生成差异和验证方案，再由负责人确认。
7. **不评分员工。** 不生成所谓认知债务分数，不以 AI 是否采纳质询、员工是否反驳 AI 来评价其理解能力。
8. **不把记录当成学习证明。** 知识资产可证明组织保存了哪些材料，不能证明员工已经掌握相应知识。
9. **不越过 WBO 权限边界。** 插件不含可执行代码，不调用外部系统，不审批、不发布、不删除、不消费，也不代替人确认。

## 8. 如何验证插件价值

首轮先选择买量归因或经营专题分析，不要同时铺开所有部门。

### 历史案例回放

选取 10～15 个已脱敏的历史案例，覆盖：

- 指标口径或数据处理错误；
- 历史结论在环境变化后失效；
- 曾被推翻的关键假设；
- 正常案例（用于识别过度质询和误拦）。

将案例分成规则提炼集与独立验证集。对比“现有 WBO”与“现有 WBO + 本插件”，尽量固定模型、任务输入、工具和验收口径；对需要时点判断的案例，隐藏当时尚未出现的信息。

记录严重错误识别、正常结论误报、必要人工修订、完成时间和推理成本。不要把单一 Token 百分比设成硬性门槛。

### 真实任务观察

重点看：

- 是否减少历史口径遗漏和过时结论误用；
- 交付前是否发现实质性判断问题；
- 已验证的规则是否减少同类错误；
- 正常任务是否被过度审查；
- 新增审核时间是否被减少的返工抵消。

修正率和质询采纳率只能作为诊断线索，不能单独代表人的判断能力或插件效果。要检验人的独立理解，应让使用者在一段时间后独立解释一个新案例。

## 9. 研究与测试边界

本插件是 WBO 的声明式工作资产，不是自主学习 Agent、数据库、自动任务路由器或独立审计系统。它不保证召回完整，不保证知识绝对正确，也不保证 AI 能发现所有因果推理问题。

WBO 的哈希和交付校验验证声明范围内的文件身份、数值和证据链接；它们不能单独证明数据采集完整、业务口径正确或结论具有因果效力。

插件示例目录不包含玩吧原始数据、内部报告、个人信息或凭据。实际知识必须保存在受控的私有 workspace。

## 10. 维护

- 插件包变更：递增 plugin.yaml 的版本号，再重新安装。
- 工作区知识变更：使用 WBO 现有 wbo note new、wbo review list 和来源复核机制。
- Skill / Workflow / 指标规则晋升：先出具差异、适用边界和回归案例，再经负责人确认。
- 禁止把私有业务数据、报告、内部链接或凭据提交到公开 WBO 仓库。
