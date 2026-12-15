# WorkBuddy installation and acceptance

Follow the plugin README. This is a client adapter, not a WBO department plugin.

1. Check the current WBO CLI. wbo continuity --help and wbo continuity hook workbuddy must exist.
2. Confirm the target WBO workspace is private and its .wbo/continuity/config.json has enabled: true.
3. Confirm WBO_WORKSPACE and, when needed, WBO_EXECUTABLE are inherited by the WorkBuddy process.
4. Add siskosun/WBO through WorkBuddy's Plugin Marketplace. Install and enable WBO Fact Continuity; do not copy files into WorkBuddy's plugin cache.
5. Fully restart WorkBuddy and run the acceptance checks in the README.
6. Verify that plugin-level UserPromptSubmit injects the active ledger and plugin-level PreToolUse denies an unguarded known-set AskUserQuestion while allowing the Agent to continue.
7. Keep confirm_tool_answers: false until a real WorkBuddy PostToolUse payload proves that tool_response.answers is the user's selected option for the exact question.
8. Do not claim Stop answer validation until the host exposes final assistant text.
