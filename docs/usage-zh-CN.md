# WBO 使用说明

在具有本机终端和文件权限的 Agent 会话中使用，例如 Codex 的本地项目会话或 Claude Code。把下面的指令复制给 Agent，将尖括号内的值换成你的工作区、资料和任务要求。本说明适用于包含报告交付修补的 WBO 0.5.1。 [修补分支](https://github.com/siskosun/WBO/tree/fix/report-delivery-051)

## WBO 能做什么

- **建立工作区。** 保存项目规则、资料、知识笔记、流程和交付物，检查工作区状态。
- **登记和提取资料。** 保留原文件、版本哈希及提取结果，可按版本追溯和对照资料。
- **搜索和积累知识。** 查找既有笔记、Skill、流程与模板，创建带来源的知识笔记。
- **运行与恢复工作流。** 记录流程步骤、人工审批、输出路径及运行回执。
- **核验报告数字。** 根据固定版本的源表、指标口径和公式重算清单里的数字，并在交付时检查。
- **创建和管理部门插件。** 集中维护部门指标、Agent Skill、工作流和报告模板，支持安装、校验和版本切换。

## 第一次安装或接入工作区

**发给 Agent**

> 请在本机安装 WBO。仓库是 https://github.com/siskosun/WBO ，使用包含报告交付修补的 `fix/report-delivery-051` 分支。源码放在 <代码目录>，私有工作区放在 <工作区绝对路径>。先检查是否已有可用安装和工作区，优先复用。需要处理 Word、Excel 或 PDF，请安装 `extract` 扩展。完成后告诉我实际运行的 WBO 路径、版本、源码提交、工作区路径和校验结果。

Agent 检查 Python 3.10 或更高版本和 Git，准备带固定子模块的源码及独立 Python 环境。它初始化或接入工作区后，读取工作区的 `AGENTS.md`、`purpose.md`、`index.md`，并运行 `wbo status`、`wbo review list`、`wbo validate` 和 `wbo workflows validate`。修补前后的安装都可能显示 `0.5.1`，核对源码提交可确认是否使用了修补版。

已有工作区时，新会话可以直接说“使用 <工作区绝对路径> 继续工作，先读工作区说明并列出当前待复核事项”。需要把 Skill 导入客户端时，先让 Agent 查看目标和导出预览，确认目的目录后再应用。选择对应项目的目录可避免把私有 Skill 导到共享位置。 [安装与 Agent 接入](../README.md#for-ai-agents)

## 提取资料并入库

**发给 Agent**

> 在 <工作区> 登记 <本机文件路径或文件列表>，提取正文、表格或关键段落，按文件生成一页带出处的摘要。请列出每份文件的来源 ID、版本、原件与提取件路径，以及提取失败或无可读文本的部分。若这是 <原来源 ID> 的更新版，按同一来源归档并列出需复核的笔记。

Agent 调用 `wbo ingest`。原件归档到 `materials/`，可用的提取结果写到 `raw/`，来源登记在 `manifests/source-registry.json`。可导入 Markdown、TXT、CSV、XLSX、DOCX、PPTX 和 PDF。Office 和 PDF 的提取使用 `extract` 扩展。扫描件和图片里的数据是否可读以实际提取结果为准。文件移名后仍属于同一来源时，Agent 使用 `--version-of` 明确关联。

资料在共享文档、数仓或其他系统时，把有权使用的连接方式一并给 Agent。它可先用已授权的工具导出文件，再交给 WBO 登记。

## 查询和沉淀知识

**发给 Agent**

> 在 <工作区> 查找 <问题> 的现有口径和相关记录。优先使用能追溯到已登记原件的笔记，列出结论、出处、适用时间和待复核事项。把这次确认的新结论写成一篇可复用笔记，给我笔记路径。

Agent 用 `wbo search` 或 `wbo query` 查找已有资产，阅读命中笔记及对应来源版本。需要留存结果时，用 `wbo note new` 创建带来源的笔记。若新版本触发待复核记录，Agent 用 `wbo review list` 找出相关笔记，交由负责人决定保留历史说法还是采用修订说法。 [知识、来源和复核](workspace-format.md#knowledge)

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

Agent 用 `wbo run show` 或 `wbo run resume` 定位当前运行，通过 `wbo run step` 记录完成情况。流程要求审批时，由人打开独立可信终端，执行 `wbo run approve "<运行 ID>" "<步骤 ID>" --actor "<审批人 ID>" -w "<工作区>"` 并按提示确认。知识复核的 `wbo review resolve` 同样由人执行。把人已完成审批的消息和运行 ID 发回 Agent，由它继续完成后续步骤。 [人工审批和权限边界](agent-permissions.md)

## 更新插件、加严交付或排查问题

| 想做什么 | 可以这样发给 Agent |
| --- | --- |
| 更新插件 | “在 <插件目录> 把 <规则> 更新到新版本。先装到 <试点工作区>，做完插件、指标和工作流检查，列出与当前版本的差异。” |
| 切换或回滚 | “把 <工作区> 的 <插件 ID> 切换到已安装的 <版本>。检查基线依赖和激活版本，给出检查结果。” |
| 强制权威口径 | “给 <报告工作流> 声明数值清单，把 <指标 ID 列表> 设为每次交付必验项。用缺失一项的样本验证会阻断完成。” |
| 排查交付失败 | “根据 <工作区、run_id 和报错> 找出失败点，核查清单、源哈希、单位、筛选条件及成稿正文的锚点，返回确切差异。” |

Agent 更新插件源文件后先提升版本，可用 `plugin install --no-activate` 暂存，再用 `plugin pin <插件ID> --version <版本>` 切换已安装快照。输出步骤的 `required_metric_ids` 指定该交付物必须验过的指标。团队可在 `manifests/workspace-policy.yaml` 设置 `require_authoritative_metrics_for_outputs: true`，统一要求正式报告逐项绑定权威指标。启用后运行 `wbo workflows validate` 核对现有流程的门禁声明。 [插件与工作区策略](workspace-format.md#declarative-plugins-and-metric-catalogs) · [工作区策略模板](../templates/workspace-policy.yaml)

遇到 Windows 归档路径受限时，请 Agent 说明失败位置和来源登记状态，再选更短的工作区路径，用原始文件重试。Markdown 锚点应直接出现在成稿可见的正文或表格行。
