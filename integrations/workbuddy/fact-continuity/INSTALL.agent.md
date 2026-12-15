# WorkBuddy installation and acceptance

Follow the plugin README. This is a client adapter, not a WBO department plugin.

1. Check the current WBO CLI. wbo continuity --help and wbo continuity hook workbuddy must exist.
2. Confirm the target WBO workspace is private and its .wbo/continuity/config.json has enabled: true.
3. Confirm WBO_WORKSPACE and, when needed, WBO_EXECUTABLE are inherited by the WorkBuddy process.
4. Add siskosun/WBO through WorkBuddy's Plugin Marketplace. Install and enable WBO Fact Continuity; do not copy files into WorkBuddy's plugin cache.
5. Fully restart WorkBuddy and run the acceptance checks in the README.
6. Do not install optional user-level PreToolUse/PostToolUse hooks until the plugin-level UserPromptSubmit path works. Merge settings; never replace the user's settings file.
7. Keep capture_mode: hash_only and confirm_tool_answers: false. Do not claim Stop answer validation until the host exposes final assistant text.
