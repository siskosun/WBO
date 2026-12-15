# WorkBuddy installation and acceptance

Follow the plugin README. This is a client adapter, not a WBO department plugin.

1. Check the current WBO CLI with `wbo continuity --help`. Do not run `wbo continuity hook workbuddy` without piping JSON to stdin; a smoke test is `python -c "print('{}')" | wbo continuity hook workbuddy`.
2. Confirm the target WBO workspace is private and its .wbo/continuity/config.json has enabled: true.
3. Confirm WBO_WORKSPACE and, when needed, WBO_EXECUTABLE are inherited by the WorkBuddy process. On Windows, install Git for Windows because command Hooks run through Git Bash; WBO_EXECUTABLE must point to wbo.exe, not a .cmd or .bat wrapper.
4. Add siskosun/WBO through WorkBuddy's Plugin Marketplace. Install and enable WBO Fact Continuity; do not copy files into WorkBuddy's plugin cache.
5. Fully restart WorkBuddy and run the acceptance checks in the README.
6. Verify that plugin-level UserPromptSubmit injects the active ledger and plugin-level PreToolUse denies an unguarded known-set AskUserQuestion while allowing the Agent to continue.
7. Keep confirm_tool_answers: false until a real WorkBuddy PostToolUse payload proves that tool_response.answers is the user's selected option for the exact question.
8. Do not claim Stop answer validation until the host exposes final assistant text.
