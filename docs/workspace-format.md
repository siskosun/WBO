# Workspace Format

## Knowledge
Knowledge notes use Markdown with YAML frontmatter. Recommended fields: title, type, status, created, updated, sources, aliases, and stale_after. Record source date, retrieval date, scope, and limitations when relevant. A SHA-256 hash identifies bytes, not truth.

## Skills
Each Skill is a folder containing SKILL.md, optional scripts/, references/, and assets/. The folder name must match the Skill name. Skills explain how to perform a class of work.

## Workflows
Workflow YAML lives under workflows/ and requires id, name, version, description, and steps. Supported step types:
- skill: invoke a named local Skill with a task.
- agent_task: natural-language task instruction.
- user_approval: explicit human approval prompt.
- local_script: workspace-relative script path.
- tool_call: named tool available to the Agent.
- output: workspace-relative output path.

WBO validates workflow definitions and records execution events. The AI Agent interprets the workflow; WBO does not execute arbitrary YAML commands.
