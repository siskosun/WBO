# WBO Fact Continuity for WorkBuddy

This is the WorkBuddy Desktop plugin adapter for WBO's task-local fact-continuity ledger. It reuses the WBO CLI and ledger; it does not create a second store, database, or calculation engine.

## What it does

The plugin registers three plugin-level command Hooks:

- `UserPromptSubmit`: creates or resumes the ledger bound to the WorkBuddy `session_id`, records a hash-only receipt for the current user query, and injects the ledger ID and brief.
- `PreToolUse` (matched to `AskUserQuestion`): denies an unguarded or stale structured cohort question while allowing the Agent to continue and recover.
- `PostToolUse` (matched to `AskUserQuestion`): can confirm a guarded relation only when `confirm_tool_answers` is explicitly enabled and the Hook payload contains a matching `tool_response.answers` map.

All three events use the same Node wrapper and `wbo continuity hook workbuddy` entry point. No manual user-level settings edit is required.

The Hook runs a small Node wrapper which invokes `wbo continuity hook workbuddy`. If WBO is missing, times out or returns invalid output, the wrapper emits `{"continue":true}` so a broken optional adapter does not block ordinary WorkBuddy prompts. If WBO is unavailable, the hook does not inject context and does not enforce the guard.

## Prerequisites

- WorkBuddy Desktop with the plugin marketplace and command-type plugin Hooks enabled. See the [official Hook reference](https://www.workbuddy.cn/docs/cli/hooks) for the host contract.
- Node.js available to the WorkBuddy Hook runner.
- WBO installed in an environment visible to WorkBuddy's Hook process. In a terminal opened with the same user environment, `wbo continuity --help` must work.
- A WBO workspace initialized with `wbo init`.
- `WBO_WORKSPACE` set in the WorkBuddy process environment, unless the WorkBuddy project working directory is itself the WBO workspace.

If the WBO executable is not on PATH, set `WBO_EXECUTABLE` to its absolute path (for example, the WBO venv's `Scripts/wbo.exe` on Windows) in the environment inherited by WorkBuddy. The plugin-level Node wrapper uses this variable. The optional user-level settings invoke `wbo` directly, so those settings additionally require the WBO Scripts directory to be on WorkBuddy's PATH.

## Install

1. Install or update WBO to the latest `main` commit. Confirm `wbo continuity hook workbuddy` is available.
2. Initialize or select the private WBO workspace:

       wbo init "C:\path\to\WBO-workspace"

3. Create `.wbo/continuity/config.json` in that workspace:

       {
         "enabled": true,
         "capture_mode": "hash_only",
         "display_guard": false,
         "confirm_tool_answers": false
       }

4. Set `WBO_WORKSPACE` in the environment inherited by WorkBuddy. On Windows PowerShell, for a persistent user-level setting:

       [Environment]::SetEnvironmentVariable("WBO_WORKSPACE", "C:\path\to\WBO-workspace", "User")

   If WBO is not on PATH, also set `WBO_EXECUTABLE` to its absolute executable path. Fully quit and restart WorkBuddy after changing the environment. On macOS/Linux, export these variables in the launcher environment before starting WorkBuddy.

5. In WorkBuddy, open **Experts · Skills · Connectors → Skills → Plugin Marketplace**, add `siskosun/WBO` as a marketplace source, then install and enable **WBO Fact Continuity**.
6. Fully quit and reopen WorkBuddy. The plugin-level Hook is loaded when the plugin is enabled.

## Optional structured-question guard

The plugin-level Hook intentionally registers only `UserPromptSubmit`, the event exercised by the public WorkBuddy Desktop plugin example. To also guard structured `AskUserQuestion` calls, merge `examples/settings.extensions.example.json` into the active WorkBuddy user settings file; do not replace existing settings or other Hook entries. The active settings file is `settings.json` inside the configuration directory used by the installed WorkBuddy build. The CodeBuddy CLI default is `~/.codebuddy/settings.json`, but WorkBuddy may use a product-specific directory; `CODEBUDDY_CONFIG_DIR` can override the directory. Confirm the actual active path before editing; do not assume the CLI default or create a second settings file.

The optional settings add:

- `PreToolUse` for `AskUserQuestion`: allow an unanchored question, but deny a question that mentions a registered set label or cardinality unless it exactly consumes a current, unexpired WBO Question Guard credential.
- `PostToolUse` for `AskUserQuestion`: when `confirm_tool_answers` is explicitly enabled, accept an affirmative answer only if it matches a displayed option and the ledger contains exactly one consumed Question Guard credential for that exact question. The adapter uses `tool_use_id` when present; otherwise it retrieves the correlation ID stored with that credential. It reads answers from `tool_response.answers` or `tool_input.answers`. If neither field contains an answer map, it skips confirmation and leaves the relation as an assumption. This remains off by default.

The guard does not intercept ordinary natural-language questions typed directly by the model. It is not an operating-system security boundary.

## WorkBuddy-specific limits

- WorkBuddy's documented `Stop` payload contains session metadata and `stop_hook_active`, but not `last_assistant_message`. WBO checks a final answer only if a future host payload supplies that field; this plugin does not register a Stop Hook and does not claim final-answer checking on current WorkBuddy payloads.
- `PreCompact` is not required: WBO updates `brief.md` atomically whenever the ledger changes (write-through snapshot).
- WorkBuddy has no `MessageDisplay` event in the documented Hook set, so WBO cannot suppress a wrong number before it is displayed.
- WorkBuddy's `UserPromptSubmit` payload can contain a joined prompt. The adapter captures only the last recognized `<user_query>` wrapper. If it cannot distinguish the current query from injected/older context, it skips message capture rather than hashing a transcript as one user message.
- The adapter defaults to hash-only capture. Setting `capture_mode` to `full` stores original prompt text in the private WBO workspace and requires an explicit privacy decision.

## Verify

1. In the same environment used by WorkBuddy, run `wbo continuity --help` and `wbo continuity hook workbuddy`.
2. Start a new WorkBuddy session and submit a harmless test prompt.
3. In the WBO workspace, run `wbo continuity show --ledger-id "<ledger_id>" -w "<workspace>"`. Confirm the ledger exists and the current prompt receipt is present.
4. Confirm the injected context names the active ledger and the brief, without exposing the raw prompt in hash-only mode.
5. If the optional settings are installed, test a known-set `AskUserQuestion` without a guard credential (it must be denied), then run a matching `wbo continuity guard` and verify the exact generated clarification can be consumed once.
6. Test normal unrelated questions and confirm they are not blocked.

GitHub CI can verify deterministic payload handling and the CLI protocol. It cannot prove the actual WorkBuddy build loaded the marketplace plugin. Record the WorkBuddy version and complete a real-client replay before claiming reduced repeat-question rates or an acceptable false-block rate.
