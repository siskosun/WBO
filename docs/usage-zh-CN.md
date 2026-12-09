# WBO 使用说明

在具有本机终端和文件权限的 Agent 会话中使用，例如 Codex 的本地项目会话或 Claude Code。把下面的指令复制给 Agent，将尖括号内的值换成你的工作区、资料和任务要求。步骤产物验收使用带 `run next` 和 `run result` 的 WBO 源码，可用 `wbo run --help` 确认可用命令。

## WBO 能做什么

- **建立和发现工作区。** 保存项目规则、资料、知识笔记、流程和交付物。用 `wbo guide` 查看当前能用的资产和规则。
- **登记和提取资料。** 支持本机文件和已授权的飞书文档链接，保留原件或快照、版本哈希与提取结果。
- **搜索和积累知识。** 查找既有笔记、Skill、流程与模板，创建带来源的知识笔记。
- **运行与恢复工作流。** 记录流程步骤、人工审批、输出路径及运行回执。
- **交接并核验步骤产物。** 将已验收的 CSV 或 JSON 交给下游，校验失败时停在当前步骤。
- **核验报告数字。** 根据固定版本的源表、指标口径和公式重算清单里的数字，并在交付时检查。
- **创建和管理部门插件。** 集中维护部门指标、Agent Skill、工作流和报告模板，支持安装、校验和版本切换。

## 第一次安装或接入工作区

**发给 Agent**

> 请在本机安装 WBO。仓库是 https://github.com/siskosun/WBO ，使用 <WBO 源码目录或指定提交>。如需步骤产物验收，请确认安装后 `wbo run --help` 列出 `next` 和 `result`。源码放在 <代码目录>，私有工作区放在 <工作区绝对路径>。先检查是否已有可用安装和工作区，优先复用。需要处理 Word、Excel 或 PDF，请安装 `extract` 扩展。完成后告诉我实际运行的 WBO 路径、版本、源码提交、工作区路径和校验结果。

Agent 检查 Python 3.10 或更高版本和 Git，准备带固定子模块的源码及独立 Python 环境。它初始化或接入工作区后，读取工作区的 `AGENTS.md`、`purpose.md`、`index.md`，并运行 `wbo guide` 查看可用的模板、流程和规则，用 `wbo status`、`wbo review list` 和 `wbo validate` 核对当前状态。安装版本号相同的情况下，核对源码提交和实际命令可确认功能是否可用。

已有工作区时，新会话可以直接说“在 <工作区绝对路径> 先运行 `wbo guide`，读工作区规则，再列出当前待复核事项”。需要把 Skill 导入客户端时，先让 Agent 查看目标和导出预览，确认目的目录后再应用。选择对应项目的目录可避免把私有 Skill 导到共享位置。 [安装与 Agent 接入](../README.md#for-ai-agents)

## Agent 进入工作区先读指南

**发给 Agent**

> 在 <工作区> 运行 `wbo guide -w "<工作区>"`。先读指南列出的规则文件，再从当前工作区选择适合任务的模板或流程。流程受阻时，根据指南定位需要核对的配置或工具。

`wbo guide` 输出 Markdown，列出本地模板、通过预检的工作流、已启用插件的可用资产和适用规则。流程列表给出可以传给 `wbo run start` 的引用。有配置问题、缺少工具或缺少必验指标的流程会单列。工作区策略、人审要求和权威指标也可在同一份指南里查看。它读取资产和策略的相关元数据，材料正文仍由 Agent 按任务需要读取。

已在工作区目录内，或已设置 `WBO_WORKSPACE` 时，可以直接运行 `wbo guide`。在普通目录里直接运行会显示初始化指引。新建工作区的 `AGENTS.md` 包含这个入口，已有工作区也可以从提示词直接调用。

## 提取资料并入库

**发给 Agent**

> 在 <工作区> 登记 <本机文件路径或文件列表>，提取正文、表格或关键段落，按文件生成一页带出处的摘要。请列出每份文件的来源 ID、版本、原件与提取件路径，以及提取失败或无可读文本的部分。若这是 <原来源 ID> 的更新版，按同一来源归档并列出需复核的笔记。

Agent 调用 `wbo ingest`。原件归档到 `materials/`，可用的提取结果写到 `raw/`，来源登记在 `manifests/source-registry.json`。可导入 Markdown、TXT、CSV、XLSX、DOCX、PPTX 和 PDF。Office 和 PDF 的提取使用 `extract` 扩展。扫描件和图片里的数据是否可读以实际提取结果为准。文件移名后仍属于同一来源时，Agent 使用 `--version-of` 明确关联。

### 直接登记飞书文档链接

**发给 Agent**

> 把这个飞书文档登记到 <工作区>。链接是 <飞书文档链接>。完成后给我来源 ID、版本哈希、飞书修订号和原件归档路径。

先使用包含此功能的 WBO 安装。已有工作区可让 Agent 预览并按确认同步 `material-ingest` Skill 1.4.0。Agent 通过本机已授权的 `lark-cli` 读取 Docx 云文档或指向云文档的 Wiki 链接，自动生成快照并登记。用户只需给出链接和目标工作区。文档读取需要当前飞书用户具备访问权限。飞书读取失败时，Agent 会报告失败原因和需要补齐的权限。

同一文档解析到同一个飞书文档 ID 时复用 WBO 来源。相同修订与正文复用版本，新修订保存为新快照。回执包含来源 ID、源版本哈希和飞书修订号。清理分享参数后的原始链接与完整读取回执保存在私有工作区 `manifests/feishu/`。涉及飞书表格、多维表格或内嵌附件时，由 Agent 使用对应的授权导出能力生成本地资料。 [资料导入 Skill](../skills/material-ingest/SKILL.md)

资料在数仓或其他系统时，把有权使用的连接方式一并给 Agent。它可先用已授权的工具导出文件，再交给 WBO 登记。

## 在 macOS 和 Windows 间共用工作区

两套安装命令和装后检查见仓库的 [AGENTS.md](../AGENTS.md#install-and-verify-wbo)。插件、Skill、模板和知识库发现会跳过 Finder 的 `.DS_Store` 和带 AppleDouble 二进制标识的侧文件。业务文件仍参与完整性校验。此前安装且旧锁已包含这类文件的插件需要保持原快照可验证。工作流的输出文件和数值清单须使用不同路径，WBO 在启动时会拦截仅大小写或 Unicode 写法不同的重名，以及含冒号、尾随句点或尾随空格的路径段。

## 查询和沉淀知识

**发给 Agent**

> 在 <工作区> 查找 <问题> 的现有口径和相关记录。优先使用能追溯到已登记原件的笔记，列出结论、出处、适用时间和待复核事项。把这次确认的新结论写成一篇可复用笔记，给我笔记路径。

Agent 用 `wbo search` 或 `wbo query` 查找已有资产，阅读命中笔记及对应来源版本。需要留存结果时，用 `wbo note new` 创建带来源的笔记。若新版本触发待复核记录，Agent 用 `wbo review list` 找出相关笔记，交由负责人决定保留历史说法还是采用修订说法。 [知识、来源和复核](workspace-format.md#knowledge)

## 执行带产物验收的工作流

**发给 Agent**

> 在 <工作区> 运行 <工作流文件>，期间为 <期间>，输入为 <资料路径或已授权工具>。把取数结果保存到 WBO 分配的暂存位置。通过列、期间和唯一键检查后，再读取 WBO 交接的正式文件生成汇总。遇到校验错误，告诉我出错步骤和规则，修正后继续。交付时给我运行 ID、汇总路径和验收回执。

Agent 先运行 `wbo run next` 读取当前步骤。对于 `action`，用 `wbo run step --status started` 取得尝试令牌和 `artifacts.<名称>.stage_path`。按需创建该路径的父目录，再将 CSV 或 JSON 写入暂存位置。随后用 `wbo run result` 提交令牌与执行状态。

```bash
wbo run next "<运行 ID>" -w "<工作区>"
wbo run step "<运行 ID>" "<步骤 ID>" --status started -w "<工作区>"
wbo run result "<运行 ID>" "<步骤 ID>" --attempt "<尝试令牌>" --status succeeded -w "<工作区>"
```

WBO 验收并冻结同一次提交的所有必需产物。下一步通过 `run next` 获得正式文件路径和 SHA-256，并从该路径读取。校验失败时，CLI 以退出码 1 返回 JSON 诊断，并关闭当前尝试。修正后重新开始该步骤。工具已明确报错时，用 `run result --status failed` 和 `--summary` 登记原因。断线恢复时，使用 `run next` 读取活动尝试的令牌和暂存路径，先核实原工具调用的结果。看到 `ready_to_finish` 后，再执行 `wbo run finish` 做最终检查。

通用流程可从工作区内的一张 CSV 开始，让第一步检查所需列、数据期间和记录主键，第二步汇总已验收的表格并输出 JSON。下游用 `{artifact: extract.rows}` 直接引用上游产物。[完整工作流示例与校验规则](workspace-format.md#action-steps-and-artifact-handoff)

## 生成报告并核验数字

**发给 Agent**

> 用 <工作区> 的 <数据路径或来源 ID> 生成 <报告名称，Markdown 或 Word>，范围为 <期间、业务、渠道>，采用 <已批准指标 ID 或口径文档>。先找可复用的流程和模板。将金额、比例及其他影响决策的数字逐项写进核验清单，绑定源版本和权威指标。交付时给我成稿路径、核验结果、运行 ID，以及仍需业务复核的内容。

Agent 根据已授权数据写成稿。使用已有工作流时，它在 `wbo run start` 返回的 `resolved_outputs` 和 `resolved_numeric_manifests` 路径生成成稿与 `.numeric.yaml`。清单描述源表版本、取数列、筛选条件、聚合、公式、单位、舍入及正文锚点。WBO 能以 CSV、TSV、XLSX 为数值核验源表，可用来源 ID 加版本，或文件路径加 SHA-256 固定输入。

Agent 用 `wbo report validate "<清单路径>" --require-pinned -w "<工作区>"` 预检清单，再以该次 `wbo run finish` 的状态和 `numeric_verifications` 回执确认交付。完成时使用运行启动时冻结的指标目录，回执保留报告、清单、源版本和指标目录哈希。单独执行 `wbo report validate` 时使用工作区现行口径。报表负责人检查取数查询的完整性、业务含义，以及清单是否覆盖所有应验的数字。 [数值清单模板](../templates/report-numeric-check.yaml) · [数字核验和交付门禁](workspace-format.md#report-numeric-checks)

已有成稿时，可以直接说“请用 <成稿路径> 和 <核验清单路径> 复算，按检查项给我实际值、期望值、单位和来源。把需要修改的位置列出来，我确认后再改稿”。

## 生成部门工作插件

**发给 Agent**

> 使用 WBO 的 `plugin-authoring` Skill，为 <部门> 生成声明式插件。插件 ID 用 <例如 growth-ops>，源目录放在 <独立插件目录>，验证工作区是 <试点工作区>。以 <已批准的指标口径、流程和报告样例> 为依据，生成部门指标、分析 Skill、带数字门禁的交付流程和报告模板。用合成数据验证一份报告，给我插件路径、版本、指标清单、流程引用名、检查结果及需负责人确认的口径。

Agent 执行 `wbo plugin init`，并按真实材料完善脚手架。插件源目录放在 WBO 代码仓和所有 WBO 工作区之外，试点数据与成稿留在私有工作区。

| 插件内容 | Agent 应填写的信息 |
| --- | --- |
| `plugin.yaml` | 部门 ID、版本、基线依赖、授权工具名称。`requires_tools` 用于检查工具是否存在。 |
| `metrics/*.yaml` | 指标 ID、批准公式、单位、必要筛选维度与输入角色。比例指标还需对齐分子分母的期间、渠道等维度。 |
| `skills/*/SKILL.md` | Agent 需要怎样取数、判断、写报告和自查。 |
| `workflows/*.yaml` | 执行步骤、人工审批、输出及数字门禁。部门流程用 `<插件ID>:<流程文件名>` 引用。 |
| `templates/` | 可复用的报告版式和正文数字定位语。 |

验收时让 Agent 执行 `wbo plugin install`、`wbo plugin check`、`wbo metrics validate`、`wbo workflows validate` 和 `wbo validate`。项目需要加载部门 Skill 时，可预览带 `--include-plugins` 的导出。业务负责人确认指标定义和适用范围后，再把插件用于正式报告。 [插件编写 Skill](../skills/plugin-authoring/SKILL.md)

可以用合成样本验证整条链路。生成 `growth-ops` 演示插件，将样本表设为 `period,amount` 与 `2026-08,12`，把 `growth-ops.sample_total` 设为流程必验项，请 Agent 生成正文“本期合计：12 元。”的报告。要求它先验证正确值，再用对照样本检查交付门禁能拦截错数、缺失清单及遗漏必验指标。 [指标模板](../templates/plugins/metrics.yaml)

## 继续流程、完成审批

**发给 Agent**

> 继续 <工作区> 的流程 <run_id>。检查当前步骤、已有产出和下一步，复用本次运行的输入与输出路径。如果在等我审批，把待审产物、审批内容和对应步骤发给我。收到我的确认后，继续登记步骤和核验最终交付。

Agent 用 `wbo run show` 或 `wbo run resume` 定位当前运行。普通步骤用 `wbo run step` 登记状态，`action` 步骤用 `wbo run next` 查询尝试与产物，用 `wbo run result` 登记验收结果。流程要求审批时，由人打开独立可信终端，执行 `wbo run approve "<运行 ID>" "<步骤 ID>" --actor "<审批人 ID>" -w "<工作区>"` 并按提示确认。知识复核的 `wbo review resolve` 同样由人执行。把人已完成审批的消息和运行 ID 发回 Agent，由它继续完成后续步骤。 [人工审批和权限边界](agent-permissions.md)

## 更新插件、加严交付或排查问题

| 想做什么 | 可以这样发给 Agent |
| --- | --- |
| 更新插件 | “在 <插件目录> 把 <规则> 更新到新版本。先装到 <试点工作区>，做完插件、指标和工作流检查，列出与当前版本的差异。” |
| 切换或回滚 | “把 <工作区> 的 <插件 ID> 切换到已安装的 <版本>。检查基线依赖和激活版本，给出检查结果。” |
| 强制权威口径 | “给 <报告工作流> 声明数值清单，把 <指标 ID 列表> 设为每次交付必验项。用缺失一项的样本验证会阻断完成。” |
| 排查交付失败 | “根据 <工作区、run_id 和报错> 找出失败点，核查清单、源哈希、单位、筛选条件及成稿正文的锚点，返回确切差异。” |

Agent 更新插件源文件后先提升版本，可用 `plugin install --no-activate` 暂存，再用 `plugin pin <插件ID> --version <版本>` 切换已安装快照。输出步骤的 `required_metric_ids` 指定该交付物必须验过的指标。团队可在 `manifests/workspace-policy.yaml` 设置 `require_authoritative_metrics_for_outputs: true`，统一要求正式报告逐项绑定权威指标。启用后运行 `wbo workflows validate` 核对现有流程的门禁声明。 [插件与工作区策略](workspace-format.md#declarative-plugins-and-metric-catalogs) · [工作区策略模板](../templates/workspace-policy.yaml)

遇到 Windows 归档路径受限时，请 Agent 说明失败位置和来源登记状态，再选更短的工作区路径，用原始文件重试。Markdown 锚点应直接出现在成稿可见的正文或表格行。


## 数据质量与报告证据联合校验

可以把下面的交付要求发给 Agent。

> 请在 <工作区> 按 <报告工作流> 交付 <报告>。先用 `wbo guide` 找到登记和核验入口，检查源表的行数与主键，复算金额，并核对每条结论引用的章节和来源版本。交付后返回运行 ID，以及每份验收清单的归档路径和 SHA-256。

使用工作区中的 `templates/data-quality-check.yaml`、`templates/query-receipt.yaml` 和 `templates/report-evidence.yaml`。质量检查与数字检查必须绑定同一来源 ID、版本和解析方式；Excel 必须使用相同工作表。质量检查只核验导出数据中实际存在的字段、空值、重复、范围、维度组合和日期覆盖，不推断数仓实际分区是否完整。跨来源计算继续使用原有数值校验。

    wbo data receipt report-checks/query.receipt.yaml -w WORKSPACE
    wbo data validate report-checks/report.quality.yaml -w WORKSPACE
    wbo report evidence-validate report-checks/report.evidence.yaml -w WORKSPACE
    wbo run start media-buying-quality-workflow.yaml -w WORKSPACE

按 run start 返回的 resolved_outputs、resolved_numeric_manifests、resolved_data_quality_manifests、resolved_evidence_manifests 填写对应文件，也可用 run next 查询。回执初次计算 SQL 哈希后应固定 sql_sha256；工作流要求回执时，每个质量来源必须关联相同版本的结果。必需检查失败时，run finish 不得将运行标记为 completed。新命令输出 UTF-8 JSON；退出码 0 表示通过、1 表示声明的规则不匹配、2 表示配置或执行错误。

SQL 参数、Job ID、来源表、分区和提取时间仍是 Agent 自报。WBO 核验本地文件及引用关系，不证明 SQL 实际执行，也不判断业务归因是否成立。证据清单支持数值检查 ID、原始来源引用和固定版本的 Wiki Claim。真实数据、SQL 和回执只留在私有工作区。详见 [联合交付校验规范](delivery-verification.md)。

**验收被拦截时**，只改清单即可解决的问题可以在原运行重新执行 `wbo run finish`。如果成稿本身要改，例如金额应从 110 更正为 100，可以给 Agent 下面的指令。

> 继续运行 <run_id>。先用 `wbo run next` 读取 `retryable_outputs`，对被拒的报告步骤执行 `wbo run step <run_id> <步骤ID> --status started`。改好成稿后，把 `--status` 改为 `completed`，登记新版本，再依次完成需要重做的后续步骤并交付。如遇人工审批，让我在自己的终端确认。

这会保留上游取数结果和旧版登记记录。如果在旧版 WBO 中已经修改成稿，升级后先执行一次 `run finish`，就能看到可重试的输出步骤。每份报告的数值、质量、查询回执和结论证据都能按完成回执中的 `manifest_snapshot_path` 和 `manifest_sha256` 独立核对。

**准备输入时**，CSV 中单独一行逗号代表一条有两个空字段的记录，空物理行会跳过。Excel 有数据的列需要表头。来源标题和引文同时填写时，引文必须在该标题对应章节内。支持结论的来源有新版本时，当前结论需重新核对。显式标记为历史的结论仍可引用已登记的版本。
