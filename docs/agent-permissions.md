# Agent permission boundary for WBO

WBO's interactive terminal challenge is an audit safeguard, not proof of human identity. A pseudo-terminal, terminal relay, or Agent that can type into the same terminal may satisfy it. The CLI cannot reliably distinguish a person from an Agent running with the same operating-system permissions.

The Agent must never invoke either command itself:

- wbo run approve <run_id> <step_id> --actor <id>
- wbo review resolve <note> --source-id <id> --disposition historical|revised --actor <id>

The Agent should display the pending approval/review and its consequences, then ask the human to run the command in a separate trusted terminal. Do not use an Agent-controlled terminal, pseudo-terminal, shell tool, or computer-use session for the confirmation.

## Claude Code example

For a local Claude Code installation, add deny rules to the user's ~/.claude/settings.json (Windows: %USERPROFILE%\.claude\settings.json) or the appropriate project settings file. Merge these entries into the existing JSON; do not replace other settings.

```json
{
  "permissions": {
    "deny": [
      "Bash(*wbo run approve *)",
      "Bash(*wbo review resolve *)",
      "PowerShell(*wbo run approve *)",
      "PowerShell(*wbo review resolve *)"
    ]
  }
}
```

Confirm the rules appear in Claude Code's /permissions view. Permission rules depend on the shell command text and can be bypassed by alternate executable paths, wrappers, scripts, direct Python calls, or other tools. This example reduces accidental direct invocation; it is not an OS security boundary. Use managed permissions, a separate operating-system account, or a constrained execution environment when a stronger boundary is required.

Official reference: https://code.claude.com/docs/en/permissions

## Optional Claude Code PreToolUse guard

Copy `templates/hooks/claude_pre_tool_use.py` to `.claude/hooks/claude_pre_tool_use.py` in the workspace, then merge the following hook into the existing `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell|Edit|Write|MultiEdit",
        "hooks": [
          {
            "type": "command",
            "command": "python .claude/hooks/claude_pre_tool_use.py",
            "timeout": 10,
            "onFailure": "block"
          }
        ]
      }
    ]
  }
}
```

Run Claude Code from the workspace root and confirm the hook appears in `/hooks`. Ensure `python` is available to the hook process; on Windows without Git Bash, configure the hook's `shell` as `powershell` and verify it with a real tool call. The script blocks `wbo run approve`, `wbo review resolve`, Python `-c` imports of `wbo.runs`/`wbo.review`, and direct Edit/Write/MultiEdit operations targeting `.wbo/runs.jsonl`, `manifests/source-registry.json`, `materials/` or `raw/`. It exits 2 with a reason, which Claude Code treats as a blocking `PreToolUse` result.

This is a client-side guardrail, not a security boundary. It does not govern other clients, MCP tools, arbitrary scripts, alternate executable paths, or processes running with the same operating-system permissions. Keep OS permissions and repository access controls as the primary boundary; retain the separate trusted-terminal rule for human approvals.
