# 候选知识与改进建议

先在 .wbo/learning-candidates/<唯一ID>/candidate.json 写入记录。建议字段：

    {
      "candidate_id": "local-unique-id",
      "status": "candidate",
      "kind": "judgment",
      "origin_run_id": null,
      "source_refs": [],
      "statement": "",
      "applicability": "",
      "counterexamples": [],
      "invalidation_signals": [],
      "target_asset": null,
      "target_version": null,
      "proposed_change": "",
      "validation_status": "not_run",
      "validation_evidence": [],
      "owner": null,
      "approval_evidence": null
    }

kind 可为 fact、judgment、method、failure、rule、open_question。实际来源填写 id、version、resource 或可核对的原始资料位置，不把候选自身当成来源。字段是交接约定，不是 WBO 内置权限/状态机。未验证、未确认的内容留在候选区，实际批准并授权后才依正常流程更新正式资产。

在 statement 中保留结论的对象、口径与证据强度。把改变结论的条件写进 applicability。只将结论确实依赖的原始版本放入 source_refs，区分背景、可替代依据、签核更正和已经重算的结果。无法定位原始版本时写明缺口，不拿摘要代替原件。

## 正式知识正文
使用 wbo note new 后保留生成的 YAML frontmatter、# 一级标题与 ## Provenance；补充事实、计算、推断、未决问题、适用范围、反例和失效信号。不另建 OKF 元数据标准，不使用未经核实的 review_after 字段。

经授权新建派生笔记时，先对照上游笔记的 sources 和原文，只为不可缺少的原始版本重复使用 --source。使用相对工作区的已归档原件路径（resource 去掉开头的 /），逐项核对生成的 id 和 version。不要直接传 Wiki 文件或把旧版替换成最新版。背景和相互可替代的材料在正文列出各自的证据定位与关系。例子中的路径需换成实际归档路径。

    wbo note new "渠道对账" --type synthesis --source "<收入口径原件路径>" --source "<渠道明细原件路径>" -w "<WORKSPACE>"

以后用 wbo review list 和正文核对来源变更，提醒按笔记产生。旧登记若与签核更正冲突，说明差异并引用已核实的更正依据，不代替人处理复核。
