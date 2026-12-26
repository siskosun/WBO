---
name: context-prepare
description: "重要业务任务前准备可追溯的历史知识、指标口径和约束；不用于自包含翻译、排版、简单计算。Prepare minimal relevant WBO business context; not for self-contained translation, formatting or simple arithmetic."
metadata:
  version: "0.2.1"
---
# 上下文准备 / Context Prepare

## 适用范围
任务实质依赖企业历史、产品机制、指标定义、既有决策或已知错法时使用。例行取数、简单计算、翻译、排版、自包含改写和不依赖内部知识的公开研究无需额外调用。

## 执行
1. 确认实际 WBO 工作区，阅读 AGENTS.md、purpose.md 和相关政策。不存在或不可访问时说明限制，不猜测路径。
2. 复用工作区核心 knowledge-query Skill 的检索、来源核验和引用规则。读取其实际文件；本插件只补充任务相关性、适用边界与失败经验，不另建索引。工作流中使用归档的本插件 Skill 及其 references/；记录实际读取的核心 Skill 路径/版本（可取得时记录哈希）。
3. 根据任务、产品名、别名、指标、时间和人群组织少量检索。用 wbo search "<query>" --scope wiki -w "<WORKSPACE>" 查找知识，再按需用 wbo query、wbo review list、wbo metrics show 及原始资料核验；方法可从 --scope skills 查找，原始证据按需查 raw。默认 all 可能返回输出、插件示例或 Skill，不能将这些当作业务事实。
4. 分清本次要复用现行结论，还是核对历史原稿。对照正文、签核更正与来源版本，只核实结论必需的依据。背景、可独立替代的依据和已重算的分支分别判断。待复核是提醒，漏登也可能影响结论。存档能证明当时的表述。
   - 同看笔记 status、source_review_status、stale_after、superseded_by、来源日期和指标版本。草稿、实验、弃用、已被替代、待复核或无效的内容仅作线索或明确限定的历史信息。需要查旧版时用 --scope wiki。核实后引用实际支持判断的证据，不自动更改笔记状态。
5. 只选能改变判断的事实、方法、失败经验和未决问题。交接时保留对象、时间窗、指标单位与分母、比较基准、数值和关键限制。先删背景，别删影响结论的条件。
   - 检索覆盖关键口径、业务约束与反证即可停止，不固定条数。保留未解决的冲突。
6. 只有缺失信息会实质改变任务时才提出一个关键问题；其他情况带着明确限定继续。
7. 依照本 Skill 旁 references/context-brief.md 输出简报。独立调用可在会话中输出；完整工作流内保存至当前运行的私有目录 .wbo/runs/<run_id>/work/context-brief.md，再由 record_context 动作形成机器可读的已接受记录。不要写入 Wiki、指标契约、Skill 或 Workflow。

## Verification
- 机器可验证：已有 WBO 来源版本和指标定义校验；完整工作流中 record_context 校验任务输入、必要 JSON 字段及类型，并记录产物哈希。
- 不能机械证明：检索完整性、原始资料是否支持每项判断、知识是否真实且仍适用。记录缺口与具体来源，不把搜索排名或来源版本一致当作真值。
- 只读是操作约束，WBO 不为本 Skill 提供独立权限沙箱。强制隔离须由宿主限制工具权限。

模板位于实际加载的本 Skill 目录旁 references/。独立调用读已导出 Skill 或已启用快照；工作流只读本次 run 的 plugin-assets/organizational-learning/skills/context-prepare/。模板不可访问时使用“范围、选用知识及来源、口径与约束、冲突、未决问题”的最小结构，并说明限制。
