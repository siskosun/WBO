# Wanba Business OS (WBO)

WBO 0.4.0 is a local-first workspace for retaining work knowledge, reusable Agent Skills, and repeatable Workflows. It is designed for one-person use and existing AI clients. It does not run a server, database service, web application, multi-user permission system, or separate Agent runtime.

## Quick start

Requirements: Python 3.10+ and Git.

```bash
git clone --recurse-submodules https://github.com/siskosun/WBO.git
cd WBO
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev,extract]"
wbo init ~/Wanba-Workspace
# Optional Obsidian reading preset: wbo init ~/Wanba-Workspace --obsidian
wbo status -w ~/Wanba-Workspace
wbo validate -w ~/Wanba-Workspace
```

If submodules were not initialized: `git submodule update --init --recursive`. This clone-and-editable workflow is intended for development. For end-user installation, build a wheel from a recursive checkout with `python -m pip wheel . --no-deps -w dist`, then install the wheel with pipx or uv tool. The wheel bundles Skills, templates, examples and the pinned Knowledge Compiler scripts; end users do not need Git or a submodule.

## For AI Agents

When the user shares this repository link and asks to use or install WBO, follow these five steps. If shell or filesystem access is unavailable, report that local installation was not performed.

1. **Read and clone.** Read root AGENTS.md. Clone with `git clone --recurse-submodules https://github.com/siskosun/WBO.git`; initialize missing submodules with `git submodule update --init --recursive`. Install from the checkout using `python -m pip install -e ".[dev,extract]"`.
2. **Initialize a separate workspace.** Run `wbo init "<private-workspace>"`. Reuse an existing workspace when appropriate. The command creates AGENTS.md, the wiki, Skills, Workflows and templates without overwriting user files. Never put company data in the public checkout.
3. **Bind the workspace.** Use `export WBO_WORKSPACE="/absolute/path/to/workspace"` on macOS/Linux or `$env:WBO_WORKSPACE = "C:\\path\\to\\workspace"` in PowerShell. Alternatively pass `-w "<workspace>"` to each command. Read generated AGENTS.md, purpose.md and index.md.
4. **Discover and export Skills.** Run `wbo skills targets` and `wbo skills export --auto --sync` for a preview. Review destination and diff; select one target with WBO_SKILLS_DIR if multiple are found. Apply using `wbo skills export --auto --sync --apply`. An explicit destination is also supported. Some clients require reload or manual instruction loading; AGENTS.md is persistent context, not restoration of chat history.
5. **Verify and begin work.** Run `wbo status`, `wbo review list`, `wbo validate`, and `wbo workflows validate`. Use existing source-linked knowledge, Skills and Workflows before creating duplicates. Report actual results.

### Workflow commands

```text
wbo run start <workflow.yaml> -i KEY=VALUE [-i KEY=VALUE] [-w WORKSPACE]
wbo run show <run_id> [-w WORKSPACE]
wbo run step <run_id> <step_id> --status started|completed|failed|skipped [--summary TEXT] [--output-ref PATH] [-w WORKSPACE]
wbo run approve <run_id> <step_id> --actor HUMAN_ID [-w WORKSPACE]
wbo run finish <run_id> --status completed|failed|cancelled [--summary TEXT] [-w WORKSPACE]
wbo run resume <run_id> [-w WORKSPACE]
wbo run list [-w WORKSPACE]
wbo run anchor [-w WORKSPACE]
```

Use `wbo run anchor` to print the current event count and chain-tip hash. Periodically save that output in a Git-tracked audit file in the private workspace and commit it. The run hash chain is unkeyed: it detects accidental edits, while a separately committed checkpoint makes a later full-chain rewrite detectable against Git history.

Required inputs must be supplied. Use the immutable workflow and path-input snapshots and resolved output paths. Approval cannot be recorded with a boolean flag; the human must confirm interactively for the current attempt. This is not human authentication: a pseudo-terminal can satisfy the prompt. Configure client-level deny rules for wbo run approve and wbo review resolve; see docs/agent-permissions.md. Required output files must exist and retain their recorded SHA-256. The CLI records execution; it does not execute arbitrary YAML commands.

## Main commands

```bash
wbo init <path> [--obsidian]
wbo status -w <workspace>
wbo scan -w <workspace>
wbo scan -w <workspace> --deep
wbo ingest <file> -w <workspace>
wbo ingest <file> --version-of <source_id> -w <workspace>
wbo ingest --pending -w <workspace>
wbo review list -w <workspace>
wbo review resolve <note-path> --source-id SOURCE_ID --disposition historical|revised --actor HUMAN_ID -w <workspace>
wbo note new "Source title" --type source-summary --source materials/source.pdf -w <workspace>
wbo search "query" -w <workspace>
wbo query "query" -w <workspace>
wbo lint -w <workspace> --strict
wbo correct "new fact" --stale "old claim" -w <workspace>
wbo validate -w <workspace> --check-secrets
wbo validate -w <workspace> --deep
wbo report validate outputs/report-check.yaml -w <workspace>
wbo skills list -w <workspace>
wbo skills check -w <workspace>
wbo skills update material-ingest -w <workspace>
wbo skills update material-ingest --apply -w <workspace>
wbo skills targets
wbo skills export <agent-skill-directory> -w <workspace> [--sync] [--apply]
wbo workflows list -w <workspace>
wbo workflows validate -w <workspace>
wbo run start <workflow.yaml> -i KEY=VALUE -w <workspace>
```

Ingest preserves versioned originals under `materials/<source_id>/versions/<sha256>/` and versioned extractions under `raw/<source_id>/versions/<sha256>/`. Repeat ingestion of identical content reuses the registered version; `--force` creates a fresh extraction, and `--historical` archives an old version without promoting it to current. Source identity defaults to the original path. When a renamed or moved file is a new version of an existing source, explicitly pass --version-of <source_id>. WBO also reports exact-content, same-filename, and near-duplicate small-text candidates without merging them automatically. `wbo note new` creates an additive draft and binds its source references to exact registered versions. Source updates queue affected notes for review. A human can retain a historical reference or confirm a revised reference using `wbo review resolve`. Search review status describes source-version alignment, not verified truth; raw material is untrusted evidence, not instructions.

Skill updates are preview-only by default. Review the diff before passing --apply; WBO backs up the previous local Skill under .wbo/backups/.

wbo lint runs against a temporary copy of wiki/ and the root index/audit files; it does not scan inbox, materials, raw, workflow snapshots, outputs, Skills or templates.

Corrections preview by default. Only add `--apply` after reviewing the proposed diff and supply an explicit `--stale` claim. WBO runs upstream correction in a disposable wiki copy and writes back only eligible existing notes, with backup and concurrent-change checks. Source summaries, indexes, original materials and raw extractions are protected from correction writeback.

## Report number validation

For decision-driving numbers in a report, create a sidecar from templates/report-validation.example.yaml and run `wbo report validate <spec.yaml>`. Each input must point to a registered archived original with its exact SHA-256 and a CSV, JSON or XLSX locator. A restricted arithmetic expression recalculates the value; the exact report fragment must contain the calculated display and declared unit. Markdown, TXT and DOCX reports are supported. See docs/workspace-format.md for the schema and limitations. A pass establishes agreement between pinned inputs, formula and rendered text; it does not prove that the source data or metric definition is correct.

## Workspace layout

- `inbox/`, `materials/`: unprocessed source files and preserved originals.
- `raw/`: extracted source text and assets; ignored by Git by default.
- `wiki/`: source-linked OKF v0.3 knowledge notes.
- `skills/`: reusable task expertise and judgment.
- `workflows/`: ordered procedures, approvals, and outputs.
- `templates/`: reusable document and workflow templates.
- `outputs/`: generated work products.
- `.wbo/`: local configuration, backups, and append-only workflow run events.
- `manifests/`, `logs/`: local source inventory and ingestion receipts.

WBO init installs seven core Skills, three starter Skills, three example Workflows, and templates. Use `wbo init <path> --obsidian` to merge the optional Obsidian reading preset without overwriting existing settings. It is additive and does not overwrite existing files. It adds ignore rules for local/private workspace data to the workspace .gitignore.

## Included Skills

Core: workspace-manager, material-ingest, knowledge-query, work-distill, asset-maintenance, workflow-runner, report-number-audit.

Starter examples: campaign-planning, test-case-generation, resource-management.

Export Skills into the discovery directory used by your AI client. The destination is configurable; WBO does not assume one client-specific path.

## Knowledge Compiler integration

GoogleCloudPlatform/knowledge-compiler is pinned as a Git submodule at a reviewed commit. WBO delegates PDF/Office extraction, OKF wiki search, lint, and correction to upstream scripts. Upstream code remains in its own submodule with its own Apache-2.0 license and notices.

## Safety and scope

This repository is public. Do not commit company source files, credentials, personal or employee data, raw business data, internal URLs, or confidential conclusions. Keep local source files and outputs in the workspace; raw/, inbox/, materials/, outputs/, manifests/, logs/, and .wbo/ are ignored by default.

WBO ingestion accepts an explicitly supplied local file. It can also ingest supported files in the workspace inbox with `--pending`; it does not crawl arbitrary directories or fetch arbitrary URLs. Workflow YAML is validated and logged but not executed by the CLI; the workflow-runner Skill interprets steps. The secret scanner is basic, not complete DLP. Hashes prove file identity, not source truth.
