# WBO WorkBuddy Hook adapter

Use this adapter when a WorkBuddy Desktop session needs WBO fact continuity across turns.

- The plugin-level `UserPromptSubmit` Hook invokes `wbo continuity hook workbuddy`, restores the session ledger, captures a hash-only receipt for the current user query, and injects the ledger brief.
- The plugin-level `PreToolUse` Hook matches the exact `AskUserQuestion` tool name. It denies unguarded or stale structured cohort questions while allowing the Agent to continue.
- `PostToolUse` confirmation is opt-in. Keep `confirm_tool_answers: false` until a real WorkBuddy run verifies that `tool_response.answers` represents the user's actual selection.
- WorkBuddy's documented Stop payload has no final assistant text, so this adapter does not claim final-answer numeric checking. Write-through snapshots make a PreCompact Hook unnecessary.
- See [the plugin README](../../README.md) for setup, privacy, limitations and acceptance.

The WBO workspace must have `.wbo/continuity/config.json` with `enabled: true`, and the WorkBuddy process must inherit `WBO_WORKSPACE` unless the project working directory itself is the WBO workspace.
