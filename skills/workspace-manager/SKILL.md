---
name: workspace-manager
description: Initialize, inspect, and organize a local Wanba Business OS workspace; export or update reusable Skills safely.
metadata:
  version: "1.4.0"
  min_wbo_version: "0.3.2"
---
# Workspace Manager

Use the WBO CLI; do not create a server or copy private business data into the public source repository.

## Setup
1. Install WBO from a clone with its Knowledge Compiler submodule initialized.
2. Run wbo init <local-path> outside the public checkout. Initialization creates AGENTS.md and is additive; existing user files are preserved. Set WBO_WORKSPACE to the workspace absolute path or pass -w. Read the generated AGENTS.md.
3. Run `wbo guide` to discover available templates, workflows and policies in the selected workspace. For an older installation, use `wbo status` and `wbo workflows list` for inventory. Use `wbo validate` for the workspace validation pass.
4. Use wbo skills targets and wbo skills export --auto --sync to preview client Skill synchronization. Select one destination via WBO_SKILLS_DIR if multiple clients are found, then use wbo skills export --auto --sync --apply after review. Explicit destination paths are also supported. Reload the client if required.

## Organization
- Put unprocessed source files in inbox/ or materials/.
- Use wbo ingest <file> to preserve external originals in materials/ and extract content into raw/.
- Use wbo note new to create source-linked draft knowledge notes and update category indexes.
- Store reusable Skills under skills/ and ordered Workflows under workflows/.
- Keep generated outputs under outputs/.

## Updating Skills and declarative plugins
Run wbo skills check to identify local differences. Run wbo skills update <name> to inspect a diff. Only after reviewing and obtaining confirmation, use --apply; WBO creates a backup before replacing the local Skill. Use wbo plugin list and wbo plugin check to inspect installed declarative plugins and workspace baseline policies. Pass --include-plugins to wbo skills export when exporting active plugin Skills, and review any cross-workspace or local-edit conflict notices before takeover.

Never commit credentials, personal data, employee data, raw business data, internal URLs, or restricted materials to the public WBO repository. Report actual paths and command results.
