# WBO workspace instructions

Read this file, purpose.md, index.md and wiki/index.md at the start of each session. The directory containing .wbo/config.json is the workspace. Set WBO_WORKSPACE to its absolute path or pass -w <workspace> to WBO commands.

- Keep the workspace outside the public WBO repository. Never send private company materials, credentials, employee data or confidential conclusions to that repository.
- Preserve original source files; use wbo ingest <file> and inspect the source before compiling knowledge.
- Use wbo search "<query>" before creating new knowledge, Skills or Workflows. Distinguish facts, calculations, inferences and unknowns.
- Use wbo note new "<title>" --type source-summary --source "<material_path>" to create a draft linked to its source.
- Preview Skill changes; review diffs before updating existing assets.
- Run wbo validate, wbo lint and wbo workflows validate after substantive changes.
- Record the actual results of workflow steps and never claim completion without verified output.
- Obtain explicit authorization before publishing, deleting, spending, changing production or access. Never approve on the user's behalf.

Use wbo run start, wbo run step, wbo run finish and wbo run list to record workflow execution. Consult skills/workflow-runner/SKILL.md for exact commands and constraints. Workflow YAML is declarative, not a shell program.
