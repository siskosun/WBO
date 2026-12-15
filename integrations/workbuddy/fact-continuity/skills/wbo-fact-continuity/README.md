# WBO WorkBuddy Hook adapter

Use this adapter when a WorkBuddy Desktop session needs WBO fact continuity across turns.

- The plugin-level UserPromptSubmit Hook calls a Node wrapper that invokes `wbo continuity hook workbuddy`.
- The plugin-level PreToolUse Hook matches `^AskUserQuestion# WBO WorkBuddy Hook adapter

Use this adapter when a WorkBuddy Desktop session needs WBO fact continuity across turns.

 and denies unguarded or stale structured cohort questions while allowing the Agent to continue.
- PostToolUse confirmation is opt-in; keep `confirm_tool_answers` disabled until a real client run verifies the user's answer payload.
- The hook resolves the private WBO workspace, binds a ledger to WorkBuddy's session_id, captures the current user query as a hash-only receipt, and injects the ledger brief.
- The plugin-level PreToolUse Hook matches AskUserQuestion and denies unguarded or stale structured cohort questions while allowing the Agent to continue.
- PostToolUse confirmation is opt-in; keep confirm_tool_answers disabled until a real client run verifies the user's answer payload.
- WorkBuddy's documented Stop payload has no final assistant text, so this adapter does not claim final-answer numeric checking. Write-through snapshots make a PreCompact hook unnecessary.
- See [the plugin README](../../README.md) for setup, privacy, limitations and acceptance.

The WBO workspace must have .wbo/continuity/config.json with enabled: true, and the WorkBuddy process must inherit WBO_WORKSPACE unless the project cwd itself is the WBO workspace.
