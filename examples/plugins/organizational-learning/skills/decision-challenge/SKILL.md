---
name: decision-challenge
description: "重要经营判断、归因或决策交付前检验证据、假设和替代解释；不用于单纯润色、翻译、排版或简单计算。Challenge material business conclusions before delivery; not for copy editing, translation, formatting or simple calculations."
metadata:
  version: "0.2.2"
---
# 判断审查 / Decision Challenge

## 适用范围
重要草稿形成后、正式交付前使用。优先处理可能改变经营判断、预算、产品改版、实验评价或后续知识复用的结论。L1 可单独调用；L2 正式审批与交付记录使用相应 learning-cycle 工作流或部门既有流程，单独质询不算正式审批。

## 执行
1. 读取任务范围、已接受的上下文（如有）、草稿和证据。只审影响决策的主张，逐句区分事实、计算、相关、因果和建议。
2. 关键判断若经过转述、条件缺失或有冲突，按注册版本回读相关原文片段。逐句核对人群、时间窗、分子分母、对照、观察成熟度和证据强度。只评这句话实际声称的内容，保留证据充分的窄结论。
   - 回读时按原始证据校正摘要。无法取得时写明缺口与影响，区分未找到、权限不足、未采集和相反证据，不推断故意隐瞒。
3. 复用核心 report-numeric-validation 和既有部门交付规则。按适用范围实际执行 wbo report validate <manifest> --require-pinned、wbo data validate、wbo report evidence-validate；记录真实结果、路径和适用边界。数值、数据质量或证据链接通过，不代表因果成立。
4. 检验最可能推翻结论的一两个替代解释，不穷举通用清单。归因任务重点核对分母、选择偏差、队列与渠道构成、同期版本/活动/价格、时间窗口、埋点与定义变更；历史判断核对失效条件。根据证据缩小结论或明确无法判断。
5. 按 blocker（主结论不成立/必须校验失败）、material（可能改变决策）、qualification（须限定范围）、minor（不改变结论）分级。实质问题应修订草稿或有证据地驳回，不把已证伪结论用免责声明保留下来。
6. 使用本 Skill 旁 references/decision-review.md 保存审查。L2 运行中将记录存于 .wbo/runs/<run_id>/work/decision-review.md，完成质询后生成真实待交付文件。未解决 blocker 不得把 challenge_decision 标为 completed；标 failed、记录原因、补证或修订后重试。通常最多两次有实质进展的修订；仍不能解决就结束本次运行，或提交明确降级的判断并重新审查。
7. 正式 output 步骤记录最终文件后，review_gate 动作再次检查实际文件、审查记录及适用校验，提交结构化记录。不得把 unresolved_blockers 虚填为 0。结构错误可重试；被冻结的交付物或重要证据需要修订，取消本次运行、保留原因并开始新运行。仅对报告字节不变的清单修复等情形使用 WBO 现有输出重试，并重走后续门禁及审批。
8. 审批前向人展示最终文件路径和实际 SHA-256、审查记录、仍存在的限制和影响。审批后不得修改已记录文件；不得代替人确认。人拒绝时记录理由，以修订后的输入开启新运行。正式交付须等 run finish 实际成功。

## Verification
- 机器可验证：review_gate 要求 review_status 为 ready、unresolved_blockers 为整数 0、必要字段类型正确，并校验上下文产物引用、成稿路径和 SHA-256。定性输出会检查 JSON 格式与必填字段，数值版还要求真实注册来源引用和最终输出数值校验。WBO 记录并重查输出和已接受 action 产物的哈希。
- 记录但不证明：Agent 填写的严重度、校验状态、质询完整性、人是否理解。字段校验不等于语义审计。审批事件不是签名或身份认证。
- 不修改权威资产、不替人审批。宿主要强制限制权限，须使用独立可信执行环境。

模板 references/decision-review.md 随本 Skill 导出并归档。运行中只读本次 run 的 plugin-assets/organizational-learning/skills/decision-challenge/，不使用后来启用的新版模板。
