# WBO 0.5.1 修补版使用说明

适用于使用 Codex、Claude Code 等本地 Agent 整理资料、运行工作流、编写部门报告的同事。本说明适用于包含报告交付修补的 WBO 0.5.1 源码。命令使用 Windows PowerShell，路径和数字均为演示。

## 1. 工具能做什么

| 场景 | 功能和入口 |
| --- | --- |
| 留存原始资料 | `wbo ingest` 登记来源、原件版本和 SHA-256，保存抽取结果。来源文件更新后，可用 `wbo review list` 找到需要复核的笔记或报告清单。 |
| 积累可引用的知识 | `wbo note new` 创建带出处的笔记。`wbo search` 搜索笔记、Skill、流程和模板，`wbo query` 查询知识库，`wbo lint` 检查笔记。 |
| 复用 Agent Skill | `wbo skills list` 查看 Skill，`wbo skills check` 看内置 Skill 是否有更新。用 `wbo skills export` 把选定工作区的 Skill 导到 Agent 客户端。 |
| 跑流程与留痕 | `wbo run start/show/step/finish` 管理步骤、交付物和运行回执。Agent 执行授权范围内的步骤，人工处理流程中声明的审批。 |
| 核验报告数字 | `wbo report validate` 用 CSV、TSV 或 XLSX 的源表重算清单里的数字，检查成稿中的数值、单位和舍入。启用报告门禁的流程按启动时的指标快照验收数字，可要求每项绑定权威口径并覆盖指定指标。 |
| 管理部门规则 | `wbo plugin init/install/check/pin` 创建、安装、检查和切换声明式插件。`wbo metrics list/show/validate` 检查指标口径。插件可提供指标、Skill、流程和模板。 |
| 查看工作区状态 | `wbo status` 查看概况，`wbo validate` 检查来源与资产，`wbo workflows validate` 校验流程定义。可在初始化时用 `--obsidian` 生成 Obsidian 阅读配置。 |

数字核验覆盖清单指定的指标。报告负责人还要核实查询覆盖范围、业务含义，以及正文里应验数字是否都在清单中。Word、Excel、PPT 和 PDF 的报告提取依赖可选的 `extract` 安装项。 [工作区格式与核验范围](workspace-format.md)

## 2. 安装与建立工作区

准备 Python 3.10 或更高版本及 Git。从已包含这次修补的 WBO 源码目录安装。把 `$wboCode` 换成修补工作树或团队交付的源码目录。工作区和插件目录分别使用你有写权限的独立短路径。

```powershell
$wboCode = 'C:\src\WBO'
Set-Location $wboCode
git submodule update --init --recursive
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[extract]"
$wbo = (Resolve-Path '.\.venv\Scripts\wbo.exe').Path
& $wbo --version

$wboWs = 'C:\wbo\pilot'
& $wbo init $wboWs
& $wbo status -w $wboWs
& $wbo validate -w $wboWs
```

让代码仓、部门插件源目录、私有数据工作区各自独立。把待处理资料放在工作区的 `inbox/`，经 `ingest` 登记后由 WBO 在 `materials/` 保留原件，在 `raw/` 保存抽取结果。交付物进入 `outputs/`。业务原件、账号凭据和实际报告保存在其授权范围内的私有工作区。 [安装与目录说明](../README.md)

## 3. 与 Agent 配合使用

把 WBO 可执行文件、工作区绝对路径、任务目标和授权数据范围一并告诉 Agent。可以直接使用这个提示词。

> 在指定的 WBO 工作区完成本月部门报告。先读工作区的 AGENTS.md、purpose.md 和 index.md，运行 status、review list 和 validate。查找已有源资料、指标定义、Skill 和流程。只用我授权的本地文件和已授权的数据工具。保留取数口径、日期、来源版本和必要证据。用流程的 run ID 推进步骤，把成稿和数字清单写到 run start 返回的路径。遇到用户审批请把待审内容和 run ID 交给我。交付时给出报告路径、核验回执及仍待业务复核的事项。

常用流程是登记资料、检索笔记、查看指标，再运行与交付对应的工作流。Agent 可以新建笔记和清单、执行明确授权的取数、运行数字校验和记录工作流步骤。WBO 将流程定义和事件保存在工作区，具体取数和撰写由 Agent 或同事完成。 `wbo run approve` 和 `wbo review resolve` 由操作者在独立可信终端执行。 [Agent 权限与人工审批](agent-permissions.md)

如果需要让客户端加载 Skill，可先查看目标，再预览导出。确认目标属于预期工作区且预览符合预期后，再加 `--apply`。私有 Skill 优先导入该项目专用的客户端目录。

```powershell
& $wbo skills targets
& $wbo skills export --auto --sync --include-plugins -w $wboWs
```

## 4. 生成部门工作插件

### 建立脚手架

插件源目录放在 WBO 代码仓和所有 WBO 工作区之外。部门插件默认使用 `department` 层。公司基线仓才使用 `--layer baseline`。

```powershell
$wboPlugin = 'C:\wbo-plugins\growth-ops'
& $wbo plugin init $wboPlugin --id growth-ops --name "Growth Ops" --department "Growth"
```

| 生成的文件 | 部门负责人和 Agent 如何改 |
| --- | --- |
| `plugin.yaml` | 填插件版本和用途。`depends_on` 添加实际需要的公司基线及最低版本。`requires_tools` 填外部授权工具的可执行文件名，例如 `department-query`。WBO 检查命令是否存在。 |
| `metrics/growth-ops-metrics.yaml` | 用部门实际口径替换示例。保留 `growth-ops.` 前缀。定义公式、单位、输入角色与筛选条件。比例指标用 `align_filters` 对齐分子分母的期间、渠道等维度，并用列名或过滤值约束输入角色。 |
| `skills/growth-ops-analysis/SKILL.md` | 写成 Agent 可执行的工作方法，覆盖输入来源、口径、例外、交付格式和验收。Frontmatter 的 `name` 与目录名一致。 |
| `workflows/growth-ops-report.yaml` | 定义步骤、审批与报告输出，使用 `growth-ops:growth-ops-analysis` 引用部门 Skill。给正式报告输出保留 `require_numeric_check: true`，或显式指定 `numeric_manifest`。用 `required_metric_ids` 列出这份报告必须通过核验的指标。 |
| `templates/report-template.md` | 定义成稿结构和可见的数值定位短语。模板示例和业务口径由负责人确认。 |

可把这项工作交给 Agent，要求它调用 `plugin-authoring` Skill，从现有获批的部门资料提取指标与流程，用一小份样本验收，并提交指标 ID、定义、单位、维度和输入角色表给负责人确认。把原始业务表、账号和报告留在私有工作区，插件的私有 Git 仓只保存可复用规则和模板。 [插件编写 Skill](../skills/plugin-authoring/SKILL.md)

### 安装、检查、升级

有公司基线依赖时，先安装所需版本的基线。以下命令以刚生成的演示脚手架为例。换成部门指标后，在 `metrics show` 中填写对应的新 ID。

```powershell
& $wbo plugin install $wboPlugin -w $wboWs
& $wbo plugin check -w $wboWs
& $wbo metrics validate -w $wboWs
& $wbo metrics show growth-ops.sample_total -w $wboWs
& $wbo workflows validate -w $wboWs
& $wbo validate -w $wboWs
```

修改插件源文件后，先更新 `plugin.yaml` 的版本，再安装新快照。用 `wbo plugin list` 核对当前版本。需要先存入新版再安排切换时，用 `plugin install --no-activate`；用 `plugin pin growth-ops --version 0.1.0` 可以切回已安装并符合工作区策略的旧版。团队可用 `templates/workspace-policy.yaml` 配置必装基线和允许版本。 [插件快照与工作区策略](workspace-format.md#declarative-plugins-and-metric-catalogs)

### 为正式交付启用权威口径

单个工作流可以在对应的 `output` 步骤下添加必验指标。例如，把下面的配置应用于演示插件里的 `deliver_report`。给已安装的插件更新流程后，提升版本并重新安装。

```yaml
- id: deliver_report
  type: output
  path: outputs/growth-ops-report.md
  require_numeric_check: true
  required_metric_ids:
    - growth-ops.sample_total
```

需要统一管理正式报告时，将下面的字段合并到工作区的 `manifests/workspace-policy.yaml`。可以从工作区 `templates/workspace-policy.yaml` 获取完整模板。已声明的基线插件和版本范围按该文件一起维护。

```yaml
schema_version: 1
require_authoritative_metrics_for_outputs: true
```

工作区启用该字段后，常见报告输出必须声明数值清单，清单中的每条核验都要绑定权威 `metric_id`。先执行 `wbo workflows validate`，补齐现有报告流程的门禁声明。只管理某份报告时，在该流程选择 `required_metric_ids` 即可，清单里遗漏任何列出的指标都会阻断完成。权威要求与必验列表在 `run start` 时冻结，运行中的报告清单只能增加自己的核验要求。

## 5. 跑一次可核验的部门报告

以下样本使用脚手架自带的 `growth-ops.sample_total`，假设 2026 年 8 月的合计为 12 元。先把上一节的必验列表加入演示插件的输出步骤，并安装这份插件版本。

```powershell
@('period,amount', '2026-08,12') |
    Set-Content -LiteralPath (Join-Path $wboWs 'inbox\sample.csv') -Encoding utf8
$src = & $wbo ingest 'inbox/sample.csv' -w $wboWs | ConvertFrom-Json
$run = & $wbo run start 'growth-ops:growth-ops-report.yaml' -w $wboWs | ConvertFrom-Json
$runId = $run.run_id
& $wbo run step $runId analyze --status started -w $wboWs
$reportRef = $run.resolved_outputs.deliver_report
$checkRef = $run.resolved_numeric_manifests.deliver_report
$reportPath = Join-Path $wboWs $reportRef
New-Item -ItemType Directory -Force -Path (Split-Path $reportPath) | Out-Null
'本期合计：12 元。' | Set-Content -LiteralPath $reportPath -Encoding utf8
```

让 Agent 把以下清单写到工作区中 `$checkRef` 指向的相对路径。把三个带尖括号的值分别替换成 `$reportRef`、`$src.source_id` 和 `$src.source_sha256`。 `require_metrics: true` 让该清单的每项核验绑定权威指标。

```yaml
schema_version: 1
require_metrics: true
report:
  path: "<REPORT_REF>"
sources:
  demo:
    source_id: "<SOURCE_ID>"
    version: "<SOURCE_SHA256>"
checks:
  - id: sample-total
    metric_id: growth-ops.sample_total
    target:
      anchor: "本期合计："
    unit: "元"
    decimals: 0
    formula: "amount"
    inputs:
      amount:
        source: demo
        column: amount
        filters:
          period: "2026-08"
        aggregation: sum
        expected_rows: 1
```

```powershell
& $wbo report validate $checkRef --require-pinned -w $wboWs
& $wbo run step $runId analyze --status completed -w $wboWs
& $wbo run step $runId confirm_release --status started -w $wboWs
& $wbo run show $runId -w $wboWs
```

人工在独立可信终端打开同一份成稿和清单，确认公式、期间及正文数字。把下面的可执行文件路径和三个占位值替换成实际值，执行后按终端提示确认。

```powershell
$wbo = 'C:\path\to\WBO\.venv\Scripts\wbo.exe'
& $wbo run approve "实际运行ID" confirm_release --actor "实际审批人ID" -w "工作区绝对路径"
```

Agent 收到人工确认后完成后续步骤。

```powershell
& $wbo run step $runId confirm_release --status completed -w $wboWs
& $wbo run step $runId deliver_report --status started -w $wboWs
& $wbo run step $runId deliver_report --status completed -w $wboWs
& $wbo run finish $runId --status completed -w $wboWs
```

以 `run finish` 返回的 `completed` 和 `numeric_verifications` 回执为交付依据。回执包含成稿、清单和源数据的哈希信息，以及启动时指标目录的 `metrics_catalog_sha256`。设置了必验指标的输出还会记录其列表。

## 6. 交付异常怎么处理

- **运行途中切换指标口径。** 已开始的运行使用自己的指标快照。新口径用于新启动的运行。单独执行 `wbo report validate` 会查询工作区现行口径，判断旧运行的交付结果时以该次 `run finish` 回执为准。早期启动的任务如果缺少口径快照，使用权威指标时按 CLI 提示重新开启运行。
- **数字正确但找不到锚点。** 将定位词和数字放在同一可见段落行或表格行。Markdown 核验跳过文首 YAML 元数据、HTML 注释和代码围栏。需要消歧时，`target.occurrence` 从 1 开始选择锚点出现次数，`target.number_index` 从 0 开始选择该锚点后的数字。
- **Windows 提示 `Windows path limit`。** 提示中的路径是受限的归档位置。换成更短的工作区目录，用原始文件重新入库。工作区的失败记录可以用于排查，成功登记的源版本仍以 source registry 为准。 [Windows 路径规则](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)
