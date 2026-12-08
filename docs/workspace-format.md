# Workspace Format

## Knowledge

Knowledge notes use Markdown with YAML frontmatter. Recommended fields: title, type, status, created, updated, sources, aliases, and stale_after. Record source date, retrieval date, scope, and limitations when relevant. A SHA-256 hash identifies bytes, not truth.

Use `wbo note new <title> --type <type> --source <workspace-relative-path>` to create an additive draft note from `templates/knowledge/knowledge-note.md` or `templates/knowledge/source-summary.md`. It fills frontmatter, binds exact source versions, and updates the matching category index. Supported types: source-summary, entity, concept, pattern, method, decision, synthesis. The AI fills the semantic content and must preserve the distinction between facts, calculations, inferences, and unknowns. Each registered source reference includes an ID and exact content version. Source updates create pending review entries. A human uses wbo review resolve with --source-id, --disposition historical|revised, and --actor; historical keeps the old reference, revised confirms the updated version.

## Skills

Each Skill is a folder containing SKILL.md, optional scripts/, references/, and assets/. The folder name must match the Skill name. Skills explain how to perform a class of work.

Source identity defaults to the original path. When a renamed or moved file belongs to an existing source, use `wbo ingest <file> --version-of <source_id>`; possible filename/content matches are warnings only and are never auto-merged. `wbo ingest --pending` processes supported inbox files and removes each only after its archived copy has passed a hash check.

Use `wbo skills check` to detect differences from built-in Skills. `wbo skills update <name>` previews a diff; `--apply` replaces the local Skill after creating a backup under .wbo/backups/.

## Workflows

Workflow YAML lives under workflows/ and requires id, name, version, description, and steps. Supported step types:
- skill: invoke a named local Skill with a task.
- agent_task: natural-language task instruction.
- user_approval: explicit human approval prompt.
- local_script: workspace-relative script path.
- tool_call: named tool available to the Agent.
- output: workspace-relative output path.

WBO validates workflow definitions and records hash-chained execution events. Inputs can be text, number, boolean, JSON, path or secret; required values must be supplied. At run start WBO freezes the definition and path inputs, records script hashes and resolves per-run output locations under outputs/runs/. The AI Agent interprets the workflow; WBO does not execute arbitrary YAML commands. Use `wbo run anchor` to export the current chain tip; periodically commit that checkpoint to a Git-tracked private audit file. The hash chain itself is unkeyed and is not tamper-proof without an external checkpoint.

## Integrity checks

`wbo scan` and `wbo validate` use size/mtime metadata caches for fast routine checks. Use `wbo scan --deep` and `wbo validate --deep` to recompute source hashes. Fast checks can miss an adversarial same-size replacement with a restored modification time; deep mode is the integrity check. Default workspace search excludes raw/ snapshots; explicitly use `wbo search <query> --scope raw` to search raw material, where older source versions are labeled superseded. User-approval steps require a separate interactive approval for the current attempt and cannot be skipped. Completing an output step requires an actual file; finishing a run rechecks recorded output hashes. This is a local audit mechanism, not strong authentication against a process with the same filesystem permissions.

## Obsidian reading

Use `wbo init <workspace> --obsidian` to add an Obsidian reading preset. The preset enables standard relative Markdown links and hides WBO operational/source folders from the file explorer. Existing app settings and ignore filters are preserved; this option does not rewrite knowledge frontmatter. `wbo validate` warns about `[[wikilinks]]` outside fenced code blocks because those links are not checked by WBO's Markdown link validator. The preset is opt-in and does not affect ordinary workspaces.

## Verifiable claims

Use the optional `claims` frontmatter only for material conclusions in decision, synthesis or other high-value notes. Each claim records a stable ID, statement, status, optional business-validity dates, recording date, and one or more evidence references. Each evidence item must match a `source_id` and SHA-256 version already listed in the note's `sources` field and the source registry. Its `locator` must include `raw_heading`, `quote`, or both. `wbo validate` normalizes whitespace and checks each supplied anchor against the registered extraction snapshot; it does not infer whether the statement is true or whether the evidence logically supports it. Use `status: superseded` with `valid_to` when a claim stops being current. Claim IDs are unique across `wiki/`, and `supersedes` must point to an existing claim ID. When a source version changes, `wbo review list` includes claims bound to the older version so a reviewer can locate affected conclusions.
