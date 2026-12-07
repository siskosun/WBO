---
name: workspace-manager
description: Initialize, inspect, and organize a local Wanba Business OS workspace; export Skills to an Agent Skills discovery directory.
metadata:
  version: "1.1.0"
---
# Workspace Manager

Use the WBO CLI; do not create a server or copy private business data into the public source repository.

## Setup
1. Install WBO from a clone with its Knowledge Compiler submodule initialized.
2. Run wbo init <local-path>. Initialization is additive and never overwrites existing files.
3. Run wbo status and wbo validate to inspect the workspace.
4. Use wbo skills export <agent-skills-directory> to copy Skills into the chosen AI client's discovery directory. The command refuses to overwrite existing Skill folders.

## Organization
- Put unprocessed source files in inbox/ or materials/.
- Preserve originals. Extracted text and assets go under raw/.
- Store source-linked, curated knowledge under wiki/.
- Store reusable Skills under skills/ and ordered Workflows under workflows/.
- Keep generated outputs under outputs/.

Never commit credentials, personal data, employee data, raw business data, internal URLs, or restricted materials to the public WBO repository. Report actual paths and command results.
