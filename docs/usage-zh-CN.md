# WBO 使用说明

WBO 默认配合能使用本机终端和文件的 Agent，例如 Codex 或 Claude Code。选一条提示词发给 Agent，把尖括号内的内容换成你的工作区、资料和交付要求。Agent 先读工作区规则和指南，再调用 WBO 完成任务。[命令行附录](#命令行附录)

## WBO 能做什么

- 登记和提取本地资料及已授权的飞书云文档，保留来源版本和提取结果。
- 检索笔记、流程和模板，将已确认的结论沉淀为带出处的知识。
- 执行和恢复工作流，把验收通过的步骤产物自动交给下游。
- 复算报告数字，核验源表质量和已声明结论的出处，保留交付回执。
- 生成和管理部门插件，复用指标、Skill、工作流和报告模板。

## 发给 Agent 的提示词

### 第一次安装或接入工作区

> 请安装或复用 WBO（https://github.com/siskosun/WBO），接入 <工作区> 并验证。

### Agent 进入工作区先读指南

> 在 <工作区> 读 WBO 指南和工作区规则，列出能用于 <任务> 的流程和模板。

### 提取资料并入库

> 把 <本地文件> 登记到 <工作区>，提取内容并给我带出处的摘要。

> 用 <已授权的数据工具> 导出 <所需数据>，登记到 <工作区> 并给我来源回执。

### 直接登记飞书文档链接

> 把 <飞书文档链接> 登记到 <工作区>，给我来源版本和飞书修订号。

### 查询和沉淀知识

> 在 <工作区> 查找 <问题>，给我结论和出处，将已确认的结论写入笔记。

### 执行带产物验收的工作流

> 在 <工作区> 用 <资料和参数> 运行 <工作流>，通过验收后给我产物和回执。

### 生成报告并核验数字

> 用 <资料> 生成 <期间> 的 <报告>，按 <指标口径> 核验数据和引文，给我成稿和核验结果。

> 用 <来源或核验清单> 核对 <已有报告>，列出差异和出处。

### 生成部门工作插件

> 用 <已批准的指标、流程和报告样例> 为 <部门> 生成插件，在 <试点工作区> 用合成数据试跑，给我插件路径和验收结果。

### 继续流程、完成审批

> 在 <工作区> 继续 <运行 ID>。遇到校验失败请说明原因，遇到审批请把待审内容发给我。

校验失败时，可把要改的地方和同一个运行 ID 告诉 Agent，修正后继续。需要人工审批或来源复核时，由负责人在独立可信终端确认。

### 更新插件、加严交付或排查问题

| 场景 | 发给 Agent 的提示词 |
| --- | --- |
| 更新插件 | 把 <插件> 的 <内容> 更新为 <要求>，先在 <试点工作区> 验证。 |
| 切换版本 | 把 <工作区> 的 <插件> 切到已安装的 <版本>，核对当前生效版本。 |
| 增加必验指标 | 在 <报告流程> 中把 <指标> 设为必验项，用漏验样本测试能否拦截。 |
| 排查交付失败 | 根据 <运行 ID 和报错> 定位失败原因，给出需要修正的位置。 |

## 命令行附录

示例中的路径和 ID 需换成实际值。需要工作区的命令可用 `-w "<工作区>"` 指定工作区，也可在该工作区内运行或事先设置 `WBO_WORKSPACE`。

### 安装与工作区检查

源码安装需要 Python 3.10 或更高版本、Git 和仓库固定的子模块。把私有工作区放在源码目录之外。Windows PowerShell 和 macOS 的标准安装命令都带 `.[extract]`，pip 会随 WBO 安装 Word、Excel、PowerPoint 和 PDF 的提取依赖。复用只装了基础包的环境且缺少提取库时，可用运行 WBO 的同一个 Python，在源码根目录执行 `python -m pip install -e ".[extract]"`。安装 wheel 时也可在实际文件名后加 `[extract]`。[平台安装命令](../AGENTS.md#install-and-verify-wbo) · [Agent 安装流程](../README.md#for-ai-agents)

| 命令 | 作用 |
| --- | --- |
| `wbo --version` | 查看当前入口的包版本。源码安装也可核对提交，以确认具体功能。 |
| `wbo init "<工作区>"` | 初始化私有工作区，写入规则、工作流、模板和 Skill。 |
| `wbo guide -w "<工作区>"` | 查看当前规则、模板、插件资产和可用流程，定位预检问题。 |
| `wbo status -w "<工作区>"` | 查看资料、笔记、插件和待复核来源的概况。 |
| `wbo validate -w "<工作区>"` | 检查工作区结构、来源引用、插件、工作流与已有验收清单。 |
| `wbo skills targets` | 查找本机 Agent 客户端可用的 Skill 目录。 |
| `wbo skills export --auto --sync -w "<工作区>"` | 预览要同步到客户端的 Skill。核对目标和差异后加 `--apply`，需包含部门 Skill 时加 `--include-plugins`。 |

### 登记、提取与检索

| 命令 | 作用 |
| --- | --- |
| `wbo scan -w "<工作区>"` | 扫描新增、修改、缺失和重复的资料。 |
| `wbo ingest "<本地文件>" -w "<工作区>"` | 登记来源，归档原件和可提取内容。移名后的更新版可加 `--version-of "<来源 ID>"`。 |
| `wbo search "<关键词>" -w "<工作区>"` | 搜索笔记、Skill、流程、模板和产物。按需用 `--scope raw` 搜索提取资料。 |
| `wbo query "<查询词>" -w "<工作区>"` | 从知识库检索匹配的笔记内容。 |
| `wbo note new "<标题>" --source "<已登记材料路径>" -w "<工作区>"` | 创建绑定来源版本的知识笔记，材料路径相对于工作区。 |
| `wbo review list -w "<工作区>"` | 列出来源更新后待复核的笔记和报告检查清单。 |

本地资料支持 Markdown、TXT、CSV、XLSX、DOCX、PPTX 和 PDF。登记后，`materials/` 保存版本化原件，`raw/` 保存提取结果，来源登记表位于 `manifests/source-registry.json`。扫描件能否提取文字以实际结果为准。[知识、来源和复核](workspace-format.md#knowledge)

飞书 Docx 或指向云文档的 Wiki 链接使用下列入口。它在用户已授权的 `lark-cli` 身份下读取文档，登记快照并返回来源 ID、版本和飞书修订号。已有工作区缺少脚本时，用 `wbo skills update material-ingest -w "<工作区>"` 预览，确认后加 `--apply`。飞书表格、多维表格和独立附件可先用对应工具导出，再登记本地文件。[资料登记 Skill](../skills/material-ingest/SKILL.md)

```text
python "<工作区>/skills/material-ingest/scripts/register_feishu.py" --doc "<飞书链接>" -w "<工作区>"
```

### 工作流、产物交接和恢复

| 命令 | 作用 |
| --- | --- |
| `wbo workflows list -w "<工作区>"` / `wbo workflows validate -w "<工作区>"` | 前者列出工作流，后者检查定义、依赖和配置。 |
| `wbo run start "<流程引用>" -w "<工作区>"` | 启动运行，冻结流程和输入快照并分配输出位置。需要传参时加 `-i "键=值"`。部门流程引用格式为 `<插件ID>:<流程文件名>`。 |
| `wbo run show "<运行 ID>" -w "<工作区>"` / `wbo run resume "<运行 ID>" -w "<工作区>"` | 读取运行状态、步骤历史和接下来要做的步骤。 |
| `wbo run next "<运行 ID>" -w "<工作区>"` | 查询当前步骤、已验收的上游产物和活动尝试。 |
| `wbo run step "<运行 ID>" "<步骤 ID>" --status started -w "<工作区>"` | 开始步骤。对普通步骤和输出步骤，用 `--status completed` 登记完成。对 `action` 步骤，开始回执会返回尝试令牌和暂存路径。 |
| `wbo run result "<运行 ID>" "<步骤 ID>" --attempt "<尝试令牌>" --status succeeded -w "<工作区>"` | 提交暂存产物供 WBO 验收。工具执行失败时，改用 `--status failed --summary "<原因>"` 关闭本次尝试。 |
| `wbo run finish "<运行 ID>" --status completed -w "<工作区>"` | 执行最终校验，登记完成并返回交付回执。 |

Agent 把文件写入开始回执的 `artifacts.<名称>.stage_path`，再提交尝试令牌。同一次尝试的必需产物全部通过后，下一步才能读取正式路径和 SHA-256。校验失败会返回 JSON 诊断并消耗本次令牌。修正后重新开始该步骤。断线时先用 `wbo run next` 恢复活动尝试，再核实原工具调用的结果。工作流可以用 `{artifact: extract.rows}` 引用上一阶段产物。[步骤产物与验收规则](workspace-format.md#action-steps-and-artifact-handoff)

### 数据质量与报告证据联合校验

| 命令 | 作用 |
| --- | --- |
| `wbo data receipt "<回执清单>" -w "<工作区>"` | 核对 SQL 文件和已登记结果的身份。先把返回的 SQL 哈希写入 `sql_sha256`，再加 `--require-pin` 核验。 |
| `wbo data validate "<质量清单>" -w "<工作区>"` | 核验源表的列、行数、空值、唯一性、范围和必需维度。加 `--require-query-receipts` 可同时要求取数回执。 |
| `wbo report validate "<数值清单>" --require-pinned -w "<工作区>"` | 按固定来源、筛选、公式、单位和舍入复算并对比成稿。 |
| `wbo report evidence-validate "<证据清单>" -w "<工作区>"` | 核对已声明结论是否出现在报告中，以及数字检查、来源章节或 Wiki 笔记结论能否链接到对应证据。 |

可从 `media-buying-quality-workflow.yaml` 做合成数据试跑。按启动回执中 `resolved_outputs`、`resolved_numeric_manifests`、`resolved_data_quality_manifests` 和 `resolved_evidence_manifests` 指定的位置写入成稿和清单。联合校验要求数值与质量清单使用相同的来源版本及解析设置。工作流交付时使用启动时的指标快照，独立数值校验使用工作区的现行口径。质量、查询回执和证据命令返回 UTF-8 JSON，退出码 0 表示通过，1 表示规则或证据不匹配，2 表示配置或执行错误。[数值清单模板](../templates/report-numeric-check.yaml) · [联合校验与示例](delivery-verification.md)

报告验收失败后，清单修正可直接重试 `wbo run finish`。成稿需修改时，先用 `wbo run next` 查 `retryable_outputs`，将被拒的输出步骤重新标为 `started`。修改后标为 `completed`，重新执行受影响的后续步骤，再验收。旧版已修改成稿的运行可在升级后先执行一次结束校验，以登记可重试状态。完成回执中的 `manifest_snapshot_path` 和 `manifest_sha256` 可用于复核每份清单。[原运行更正流程](delivery-verification.md#correcting-a-rejected-report)

SQL 回执核对本地文件身份，查询参数和 Job ID 由 Agent 记录。报表负责人核实查询口径、业务含义和必验项目的覆盖范围。

### 部门插件的生成与维护

| 命令 | 作用 |
| --- | --- |
| `wbo plugin init "<独立插件目录>" --id "<插件 ID>" --department "<部门>"` | 创建部门插件脚手架。插件源码目录放在 WBO 代码仓和私有工作区之外。 |
| `wbo plugin install "<插件目录>" -w "<试点工作区>"` | 安装并激活已校验的插件快照。加 `--no-activate` 可先安装待切换的版本。 |
| `wbo plugin check -w "<试点工作区>"` | 校验启用插件及锁定文件，检查依赖、工作区策略和声明的工具。 |
| `wbo metrics validate -w "<试点工作区>"` | 核对启用插件和工作区的指标定义。 |
| `wbo plugin pin "<插件 ID>" --version "<版本>" -w "<工作区>"` | 切换到已安装的目标版本。 |

Agent 根据已批准材料填写插件清单、指标定义、Skill、工作流和模板，提升版本后再安装更新。输出步骤可用 `required_metric_ids` 指定必验指标，工作区策略可统一要求报告绑定权威指标。在试点工作区检查插件、指标、流程和工作区，并分别用正确、错数和缺少必验项的合成样本核对放行和拦截。指标口径仍由部门负责人确认。[插件编写 Skill](../skills/plugin-authoring/SKILL.md) · [指标模板](../templates/plugins/metrics.yaml) · [插件与工作区策略](workspace-format.md#declarative-plugins-and-metric-catalogs)

### 人工审批与来源复核

以下命令由负责人在独立可信终端交互执行。审批完成后，把运行 ID 发回 Agent 以继续后续步骤。[人工审批和权限边界](agent-permissions.md)

| 命令 | 作用 |
| --- | --- |
| `wbo run approve "<运行 ID>" "<步骤 ID>" --actor "<审批人 ID>" -w "<工作区>"` | 确认当前步骤尝试的审批。 |
| `wbo review resolve "<笔记路径>" --source-id "<来源 ID>" --disposition historical --actor "<负责人 ID>" -w "<工作区>"` | 确认保留历史来源。`--disposition revised` 用于确认已修订的引用。 |

### 在 macOS 和 Windows 间共用工作区

输出文件和数值清单须用独立路径。工作流启动时会检查仅大小写或 Unicode 写法不同的重名，以及冒号、尾随句点或空格。Finder 元数据和 AppleDouble 侧文件在资产发现时会跳过。旧版插件快照若已经锁定这些条目，应按当时的快照校验。
