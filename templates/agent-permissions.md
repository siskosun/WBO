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
