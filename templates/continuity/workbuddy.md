# WorkBuddy Desktop Hook 接入说明

本适配器通过 WorkBuddy 插件市场分发。插件级 Hook 自动注册 `UserPromptSubmit`、`PreToolUse` 和 `PostToolUse`；后两者只匹配 `AskUserQuestion`。三个事件调用同一个 `wbo continuity hook workbuddy` 入口。

## 前置条件

- WorkBuddy Desktop 已启用插件市场和命令型插件 Hook。
- WorkBuddy Hook 运行环境能启动 Node.js。
- Windows 用户必须安装 Git for Windows；WorkBuddy 通过 Git Bash 执行命令型 Hook，不使用 PowerShell 或 cmd.exe。
- WBO CLI 对 WorkBuddy Hook 进程可见；在相同环境的终端运行 `wbo continuity --help` 应成功。
- 已初始化私有 WBO 工作区，并创建 `.wbo/continuity/config.json`。
- WorkBuddy 进程环境中设置 `WBO_WORKSPACE`；只有当项目当前目录本身就是 WBO 工作区时才可以省略。

如果 WBO CLI 不在 PATH 中，设置 `WBO_EXECUTABLE` 为可执行文件的绝对路径。Windows 应指向虚拟环境 `Scripts\wbo.exe`，不要指向 `.cmd` 或 `.bat` 包装脚本；Node 包装程序会直接启动该可执行文件。

## 安装

1. 更新 WBO，运行 `wbo continuity --help` 确认命令可用。
2. 初始化或选择工作区：

       wbo init "C:\path\to\WBO-workspace"

3. 在工作区创建 `.wbo/continuity/config.json`：

       {
         "enabled": true,
         "capture_mode": "hash_only",
         "display_guard": false,
         "confirm_tool_answers": false
       }

4. 将 `WBO_WORKSPACE` 设置为工作区绝对路径。Windows PowerShell 可设置为用户环境变量：

       [Environment]::SetEnvironmentVariable("WBO_WORKSPACE", "C:\path\to\WBO-workspace", "User")

   如果 WBO 不在 PATH 中，同时设置 `WBO_EXECUTABLE`。完全退出并重新启动 WorkBuddy。macOS/Linux 用户应在启动 WorkBuddy 的环境中导出这些变量。

5. 在 WorkBuddy 的「专家 · 技能 · 连接器 → 技能 → 插件市场」添加 `siskosun/WBO`，安装并启用 **WBO Fact Continuity**。
6. 完全退出并重新启动 WorkBuddy。
7. 使用 `/plugin validate` 或 `codebuddy plugin validate` 检查插件清单、Skill 和 Hook 配置。

## 插件级 Hook 做什么

插件根目录的 `hooks/hooks.json` 自动注册三个事件，不需要在 `plugin.json` 中重复声明 Hook 路径。

`UserPromptSubmit` 每轮会：

1. 根据 WorkBuddy 的 `session_id` 创建或恢复该会话的任务账本。
2. 从拼接后的 prompt 中提取最后一个可识别的 `<user_query>`，避免把历史消息和注入上下文当成当前用户原话。
3. 默认只记录消息哈希和回执，不保存原文。
4. 注入账本 ID、当前消息回执和 brief。账本中的标签、引用和数值按数据处理，不按指令处理。

`PreToolUse` 会检查结构化提问是否明确指向已登记的群体，或重复确认账本中同单位的群体人数。人数不用于推断集合身份。若问题没有对应的当前 Question Guard 凭证，Hook 只拒绝该工具调用，Agent 仍可继续处理并修正问题。

`PostToolUse` 仅在 `confirm_tool_answers: true` 时尝试确认关系。适配器只读取 `tool_response.answers`，不读取可能由模型提供的 `tool_input.answers`。官方 Hook 文档没有明确规定 `AskUserQuestion` 的答案字段，因此在真实 WorkBuddy 客户端确认答案来源之前，应保持 `confirm_tool_answers: false`。

如果 Node 包装脚本无法启动 WBO、WBO 超时或返回无效 JSON，脚本输出 `{"continue":true}`，让 WorkBuddy 正常处理用户消息或工具调用。此时账本注入和提问拦截不会生效。

## WorkBuddy 的已知限制

- 普通自然语言提问不会经过 `AskUserQuestion`；`AskUserForStructuredInput` 也尚未纳入检查，因此仍可能绕过拦截。
- 官方 Stop 输入示例不包含 `last_assistant_message`。当前不注册 Stop 回答校验，不能声称它会检查最终回复中的数字。
- WorkBuddy 没有可用的 MessageDisplay 适配，不能在数字显示前替换文本。
- WBO 在每次账本写入后原子更新 `brief.md`，所以不需要 PreCompact 才能保存账本状态。
- WorkBuddy 的 UserPromptSubmit 可能传入拼接后的对话。适配器只提取最后一个可识别的 `<user_query>` 包装；无法区分当前问题和历史上下文时，不保存消息回执。
- 默认只保存消息哈希。只有明确接受隐私影响后才将 `capture_mode` 改为 `full`。
- 该适配器不是操作系统级安全边界。

## 验收

1. 在 WorkBuddy 使用的同一终端环境中确认 `wbo continuity --help` 可运行。不要在没有 stdin 的情况下直接运行 Hook 命令；可用 `python -c "print('{}')" | wbo continuity hook workbuddy` 做空输入测试。
2. 开始新的 WorkBuddy 会话并发送一条无敏感信息的测试消息。
3. 在工作区运行 `wbo continuity show --ledger-id "<ledger_id>" -w "<工作区>"`，确认账本和当前消息回执已写入。
4. 确认模型收到当前账本 ID 和 brief；hash-only 模式下，原始提示词不应出现在账本摘要或 Hook 输出中。
5. 安装插件后直接测试：未持有凭证的已知集合 `AskUserQuestion` 应被拒绝；运行匹配的 `wbo continuity guard` 后，完全相同的澄清问题只允许消费一次。
6. 再测试一个不涉及账本数字的普通问题，确认不会被拦截。
7. 在检查真实 `PostToolUse` 答案来源、工具调用关联和选项之前，不要启用自动关系确认。

CI 只能验证确定性逻辑和 Hook 协议，不能证明目标 WorkBuddy 版本已实际加载插件。必须记录客户端版本并完成真实客户端回放后，才能报告重复提问率和误拦率。
