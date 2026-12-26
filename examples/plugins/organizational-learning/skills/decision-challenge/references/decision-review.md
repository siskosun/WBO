# 关键判断审查

## 判断及证据
| ID | 结论与范围 | 证据定位及版本 | 类型 | 最强反证/替代解释 |
|---|---|---|---|---|

回读过原件时，在证据定位中注明对应版本和段落或表格。摘要与原文有差异时，写明哪项判断需要收窄、保留或修正。

## 问题与处理
| ID | 严重度 | 状态 | 影响 | 修订或驳回依据 |
|---|---|---|---|---|
严重度：blocker / material / qualification / minor。未解决 blocker 必须阻断。

## 结论与限制
最终结论、未解决问题、适用条件、失效信号、哪些证据会改变判断。记录实际运行的数值/数据/证据校验结果，未执行不得写通过。

## 结构化交接
review_gate 依据实际冻结输出填写 JSON，必需字段见工作流 action.artifacts.review.checks：
- task_brief、delivery_kind、review_status（ready 或 blocked）、unresolved_blockers（整数）、findings（数组）、limitations（数组）；
- deliverable_path、deliverable_sha256（来自 output 步骤及实际文件）、numeric_preflight（数值版 passed，定性记录 not_applicable）；
- context_refs（已接受 record_context.context 的 artifact_id、sha256）、source_refs（注册来源 id/version/resource；数值版至少一项）。
每个 findings 元素建议包含 id、severity、status、claim、evidence_refs、disposition。阻断数与 findings 应一致；现有 CLI 只校验顶层声明、固定值和指定引用，不能核实严重度分类或因果推理。不用空 findings 掩盖问题。

人审前展示实际文件路径、哈希、审查记录及限制。若有 blocker，保留真实审查记录并拒绝完成。
