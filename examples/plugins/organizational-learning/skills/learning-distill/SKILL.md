---
name: learning-distill
description: "任务后提炼值得复用的业务知识、失败经验和防错规则候选；不用于每次会话或未经验证结论的自动入库。Distill durable learning into isolated review candidates; not for routine conversations or automatic promotion."
metadata:
  version: "0.2.1"
---
# 经验提炼 / Learning Distill

## 适用范围
业务任务完成或失败原因已核实后，且确实产生可复用经验时使用。独立于交付运行：交付合格但没有新经验仍算交付成功，学习失败不改变已验证的交付状态。失败任务只沉淀经核实的失败原因，不将未验证的业务结论变成事实。

## 执行
1. 阅读实际任务、最终成果或失败记录、质询发现、人工纠正和结果。确认交付状态，不声称未完成任务已通过。
2. 复用工作区核心 work-distill Skill 的经验分类、查重、资产更新与验证方法。此时只使用提炼与提案部分，不执行其创建 Wiki 笔记或修改资产的步骤。按 knowledge-query 核验来源，检查既有知识、Skill、Workflow 和指标契约，避免重复。
3. 没有耐久的新增经验时报告“无候选”，无需生成文件或启动审批。区分事实/判断、方法、失败经验、规则和未决问题，选择已有 WBO 载体。
4. 每个候选写入私有工作区 .wbo/learning-candidates/<唯一候选ID>/candidate.json，必要时在同目录写 proposal.md 或 replay.md。该目录不参与默认 search、query 或 inbox 批量摄取。不得把候选内容写到 wiki/、knowledge/、inbox/、outputs/、skills/、workflows/、metrics/，也不得通过 ingest 注册候选为原始证据；引用真正的原始来源和版本。
5. 提炼时保留证据强度和观察是否成熟。区分相关与因果、归因与增量、预测与实绩。原文支持到哪一步就写到哪一步。
   - 按 references/candidate-record.md 记录原始来源与版本、适用边界、反例或失效条件、目标资产及版本、修改建议、验证计划与真实结果。初始状态为 candidate，未独立回放写 not_run。生成提案不等于验证或获批。
6. 确定性错法优先建议指标契约、数据质量规则或回归测试；方法用 Skill/Workflow；事实和有条件判断用现有 Wiki。语义/因果判断不得伪装成确定性验证器。使用 references/rule-promotion.md 与 references/replay-case.md。
7. 汇总候选路径、价值、最小改动、独立验证结果或待测事项。能一次确认的候选合并呈报，不要求每次任务做复盘。
8. 只有实际负责人审核、独立验证通过且另行授权实施后，才按核心 work-distill 和相应资产的正式更新流程处理。使用 wbo note new 创建有真实来源的正式待审 Wiki 笔记；保留生成的 frontmatter、一级标题及 Provenance，补充适用条件，不自行将 draft 改为权威状态。已有资产先给出差异、备份/回滚方式并由负责人确认。运行 wbo validate、必要时 wbo lint --strict、wbo metrics validate、wbo workflows validate；未完成独立验证或确认则留在候选区。
9. 记录真实人工处置、验证证据、最终写入的资产路径与版本；没有确认不得填写 approved。未经授权不发布、不提交、不自动晋升。

## Verification
- 可验证：实际候选路径、来源注册版本、独立回归结果、正式资产变更后的 WBO 校验。候选 JSON 是最小交接约定，wbo validate 不自动校验私有目录的状态机。
- 不能证明：经验普遍有效、所有 Agent 均遵守候选区写入限制、员工已获得独立能力。实际权限由宿主负责，审批留痕不提供身份保证。
- 模板位置：实际 Skill 目录旁 references/，不是工作区根 templates/。候选属于私有工作区，不写入公共插件包或快照。
