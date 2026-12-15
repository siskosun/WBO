# WorkBuddy Desktop Hook 接入说明

本适配器通过 WorkBuddy 插件市场分发。插件级 Hook 自动注册 `UserPromptSubmit`、`PreToolUse` 和 `PostToolUse`；后两者只匹配 `AskUserQuestion`。三个事件调用同一个 `wbo continuity hook workbuddy` 入口。

## 前置条件

- WorkBuddy Desktop 已启用插件市场和扩展插件 Hook。
- WorkBuddy Hook 运行环境能启动 Node.js。
- WBO CLI 对 WorkBuddy Hook 进程可见；在相同环境的终端运行 `wbo continuity --help` 应成功。
- 已初始化私有 WBO 工作区，并创建 `.wbo/continuity/config.json`。
- WorkBuddy 进程环境中设置 `WBO_WORKSPACE`；只有当项目当前目录本身就是 WBO 工作区时才可以省略。

如果 WBO CLI 不在 PATH 中，设置 `WBO_EXECUTABLE` 为 `wbo.exe` 或 `wbo` 的绝对路径。插件级 Node 包装脚本会使用这个变量。注意，可选用户级 settings 配置直接调用 `wbo`，因此还必须把 WBO 的 Scripts 目录加入 WorkBuddy 的 PATH。

## 安装

1. 更新 WBO，确认 `wbo continuity hook workbuddy` 可用。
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

## 插件级 Hook 做什么

插件清单 `.codebuddy-plugin/plugin.json` 引用 `hooks/hooks.json`。该文件注册 `UserPromptSubmit`，并为 `AskUserQuestion` 注册 `PreToolUse` 与 `PostToolUse`。WorkBuddy 插件 Hook 通过 `CODEBUDDY_PLUGIN_ROOT` 定位 Node 包装脚本；包装脚本再调用 WBO CLI。

每轮用户提问时，WBO 会：

1. 根据 WorkBuddy 的 `session_id` 创建或恢复该会话的任务账本。
2. 从拼接后的 prompt 中提取最后一个可识别的 `<user_query>`，避免把历史消息和注入上下文当成当前用户原话。
3. 默认只记录消息哈希和回执，不保存原文。
4. 注入账本 ID、当前消息回执和 brief。账本中的标签、引用和数值按数据处理，不按指令处理。

如果 Node 包装脚本无法启动 WBO、WBO 超时或返回无效 JSON，脚本输出 `{"continue":true}`，让 WorkBuddy 正常处理用户消息。此时账本注入和提问拦截不会生效。

## 可选的结构化提问拦截

插件级 Hook 只自动注册 `UserPromptSubmit`。如需拦截结构化 `AskUserQuestion`，将插件目录中的 `examples/settings.extensions.example.json` 合并到 WorkBuddy 实际使用的用户级 settings 文件。应将配置合并到当前 WorkBuddy 实际使用的配置目录中的 `settings.json`。CodeBuddy CLI 默认路径是 `~/.codebuddy/settings.json`，但 WorkBuddy 可能使用独立的产品配置目录；`CODEBUDDY_CONFIG_DIR` 可以覆盖配置目录。先确认当前安装版本实际使用的路径，不要直接假定 CLI 默认路径，也不要另建一份配置文件或覆盖原有设置。

该配置增加：

- `PreToolUse`：只匹配 `AskUserQuestion`。问题命中已登记集合名称或人数时，必须持有当前有效的 Question Guard 凭证，否则拒绝该工具调用。
- `PostToolUse`：仅在 `confirm_tool_answers: true` 且答案与展示选项匹配时，才尝试确认关系。若 Hook 输入提供 `tool_use_id`，适配器直接使用；否则从账本中查找该问题唯一对应的已消费 Question Guard 凭证，并使用其中保存的关联 ID。答案从 `tool_response.answers` 或 `tool_input.answers` 读取。如果宿主没有在这两个位置提供答案映射，适配器会跳过确认，关系仍保持 assumption。默认关闭。

普通自然语言提问不会经过 `AskUserQuestion`，因此仍可能绕过 PreToolUse。该适配器不是操作系统级安全边界。

## WorkBuddy 的已知限制

- 官方 Stop 输入示例不包含 `last_assistant_message`。当前不注册 Stop 回答校验，不能声称它会检查最终回复中的数字。
- WBO 在每次账本写入后原子更新 `brief.md`，所以不需要 PreCompact 才能保存账本状态。
- 当前没有可用的 MessageDisplay 适配，不能在数字显示前替换文本。
- WorkBuddy 的 UserPromptSubmit 可能传入拼接后的对话。适配器只提取最后一个可识别的 `<user_query>` 包装；无法区分当前问题和历史上下文时，不保存消息回执。
- 默认只保存消息哈希。只有明确接受隐私影响后才将 `capture_mode` 改为 `full`。

## 验收

1. 在 WorkBuddy 使用的同一终端环境中确认 `wbo continuity --help` 和 `wbo continuity hook workbuddy` 可运行。
2. 开始新的 WorkBuddy 会话并发送一条无敏感信息的测试消息。
3. 在工作区运行 `wbo continuity show --ledger-id "<ledger_id>" -w "<工作区>"`，确认账本和当前消息回执已写入。
4. 确认模型收到当前账本 ID 和 brief；hash-only 模式下，原始提示词不应出现在账本摘要或 Hook 输出中。
5. 启用可选用户级 Hook 后，测试未持有凭证的已知集合问题会被拒绝；运行匹配的 `wbo continuity guard` 后，完全相同的澄清问题只允许消费一次。
6. 再测试一个不涉及账本数字的普通问题，确认不会被拦截。

CI 只能验证确定性逻辑和 Hook 协议，不能证明目标 WorkBuddy 版本已实际加载插件。必须记录客户端版本并完成真实客户端回放后，才能报告重复提问率和误拦率。
