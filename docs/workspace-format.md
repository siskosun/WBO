# Workspace Format

## Knowledge

Knowledge notes use Markdown with YAML frontmatter. Recommended fields: title, type, status, created, updated, sources, aliases, and stale_after. Record source date, retrieval date, scope, and limitations when relevant. A SHA-256 hash identifies bytes, not truth.

Use `wbo note new <title> --type <type> --source <workspace-relative-path>` to create an additive draft note. It creates provenance metadata and updates the matching category index. Supported types: source-summary, entity, concept, pattern, method, decision, synthesis. The AI fills the semantic content and must preserve the distinction between facts, calculations, inferences, and unknowns.

## Skills

Each Skill is a folder containing SKILL.md, optional scripts/, references/, and assets/. The folder name must match the Skill name. Skills explain how to perform a class of work.

Use `wbo skills check` to detect differences from built-in Skills. `wbo skills update <name>` previews a diff; `--apply` replaces the local Skill after creating a backup under .wbo/backups/.

## Workflows

Workflow YAML lives under workflows/ and requires id, name, version, description, and steps. Supported step types:
- skill: invoke a named local Skill with a task.
- agent_task: natural-language task instruction.
- user_approval: explicit human approval prompt.
- local_script: workspace-relative script path.
- tool_call: named tool available to the Agent.
- output: workspace-relative output path.

WBO validates workflow definitions and records execution events. The AI Agent interprets the workflow; WBO does not execute arbitrary YAML commands. User-approval steps cannot be completed or skipped in the run log without an explicit confirmation flag.
