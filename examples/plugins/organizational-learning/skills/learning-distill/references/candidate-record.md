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

## 正式知识正文
使用 wbo note new 后保留生成的 YAML frontmatter、# 一级标题与 ## Provenance；补充事实、计算、推断、未决问题、适用范围、反例和失效信号。不另建 OKF 元数据标准，不使用未经核实的 review_after 字段。
