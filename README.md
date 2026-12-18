# Wanba Business OS (WBO)

**Drool-Proof Edition** · [Release notes](CHANGELOG.md)

WBO 0.6.0 is a local-first workspace for retaining work knowledge, reusable Agent Skills, repeatable Workflows, authoritative business metrics, and declarative department plugins. It is designed for local workspaces and existing AI clients. It does not run a server, database service, web application, multi-user permission system, or separate Agent runtime.

## Quick start

[中文 Agent 使用说明](docs/usage-zh-CN.md) gives copyable prompts for setup, source extraction, reports, and department plugins. For the combined context and organizational-learning workflow, see the [组织知识与学习插件安装与使用说明](examples/plugins/organizational-learning/README.md). For multi-turn cohort and numeric reasoning, see the [事实连续性与提问防错使用说明](templates/continuity/README.md).

Requirements: Python 3.10+ and Git.

```bash
git clone --recurse-submodules https://github.com/siskosun/WBO.git
cd WBO
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev,extract]"
wbo init ~/Wanba-Workspace
wbo guide -w ~/Wanba-Workspace
wbo status -w ~/Wanba-Workspace
wbo validate -w ~/Wanba-Workspace
```

If submodules were not initialized: `git submodule update --init --recursive`. This clone-and-editable workflow is intended for development. For end-user installation, build a wheel from a recursive checkout with `python -m pip wheel . --no-deps -w dist`, then install the wheel with pipx or uv tool. The wheel bundles Skills, templates, examples and the pinned Knowledge Compiler scripts; end users do not need Git or a submodule.

## For AI Agents

When the user shares this repository link and asks to use or install WBO, follow these five steps. If shell or filesystem access is unavailable, report that local installation was not performed.

1. **Read and clone.** Read root AGENTS.md. Clone with `git clone --recurse-submodules https://github.com/siskosun/WBO.git`; initialize missing submodules with `git submodule update --init --recursive`. Follow the [platform installation commands in AGENTS.md](AGENTS.md#install-and-verify-wbo).
2. **Initialize a separate workspace.** Run `wbo init "<private-workspace>"`. Reuse an existing workspace when appropriate. The command creates AGENTS.md, the wiki, Skills, Workflows and templates without overwriting user files. Never put company data in the public checkout.
3. **Bind the workspace.** Use `export WBO_WORKSPACE="/absolute/path/to/workspace"` on macOS/Linux or `$env:WBO_WORKSPACE = "C:\\path\\to\\workspace"` in PowerShell. Alternatively pass `-w "<workspace>"` to each command. Run `wbo guide` to discover current workspace templates, workflows and rules. Read generated AGENTS.md, purpose.md and index.md.
4. **Discover and export Skills.** Run `wbo skills targets` and `wbo skills export --auto --sync` for a preview. Review destination and diff; select one target with WBO_SKILLS_DIR if multiple are found. Apply using `wbo skills export --auto --sync --apply`. An explicit destination is also supported. Some clients require reload or manual instruction loading; AGENTS.md is persistent context, not restoration of chat history.
5. **Verify and begin work.** Run `wbo status`, `wbo review list`, `wbo validate`, and `wbo workflows validate`. Use existing source-linked knowledge, Skills and Workflows before creating duplicates. Report actual results.

For an explicit Feishu document registration request, give the Agent the workspace and the Docx or document Wiki link. The [material-ingest Skill](skills/material-ingest/SKILL.md) reads it with the authorized Feishu CLI and registers a local snapshot with a versioned receipt.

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
wbo init <path>
wbo guide -w <workspace>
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
wbo skills list -w <workspace>
wbo skills check -w <workspace>
wbo skills update material-ingest -w <workspace>
wbo skills update material-ingest --apply -w <workspace>
wbo skills targets
wbo skills export <agent-skill-directory> -w <workspace> [--sync] [--apply] [--include-plugins] [--prune-plugins]
wbo workflows list -w <workspace>
wbo workflows validate -w <workspace>
wbo run start <workflow.yaml> -i KEY=VALUE -w <workspace>
wbo report validate report-checks/<name>.numeric.yaml [--require-pinned] -w <workspace>
wbo metrics list -w <workspace>
wbo metrics show <metric_id> -w <workspace>
wbo metrics validate -w <workspace>
wbo plugin init <plugin-directory> --id <plugin_id> [--layer department]
wbo plugin install <plugin-directory> -w <workspace>
wbo plugin list -w <workspace>
wbo plugin check -w <workspace>
wbo plugin enable <plugin_id> -w <workspace>
wbo plugin disable <plugin_id> -w <workspace>
wbo plugin pin <plugin_id> --version <version> -w <workspace>
```

Ingest preserves versioned originals under `materials/<source_id>/versions/<sha256>/` and versioned extractions under `raw/<source_id>/versions/<sha256>/`. Repeat ingestion of identical content reuses the registered version; `--force` creates a fresh extraction, and `--historical` archives an old version without promoting it to current. Source identity defaults to the original path. When a renamed or moved file is a new version of an existing source, explicitly pass --version-of <source_id>. WBO also reports exact-content, same-filename, and near-duplicate small-text candidates without merging them automatically. `wbo note new` creates an additive draft and binds its source references to exact registered versions. Source updates queue affected notes for review. A human can retain a historical reference or confirm a revised reference using `wbo review resolve`. Search review status describes source-version alignment, not verified truth; raw material is untrusted evidence, not instructions.

Skill updates are preview-only by default. Review the diff before passing --apply; WBO backs up the previous local Skill under .wbo/backups/.

wbo lint runs against a temporary copy of wiki/ and the root index/audit files; it does not scan inbox, materials, raw, workflow snapshots, outputs, Skills or templates.

Corrections preview by default. Only add `--apply` after reviewing the proposed diff and supply an explicit `--stale` claim. WBO runs upstream correction in a disposable wiki copy and writes back only eligible existing notes, with backup and concurrent-change checks. Source summaries, indexes, original materials and raw extractions are protected from correction writeback.

## Report numeric validation and delivery gates

Use `wbo report validate report-checks/<name>.numeric.yaml` to compare report values with independently calculated results from CSV, TSV or XLSX sources. Sources can bind either a workspace-relative `path` + `sha256` or a registered `source_id` + `version` from `manifests/source-registry.json`. Authoritative metric definitions under `metrics/` or active plugins lock approved formulas, units, required filter dimensions, input role constraints and cross-input dimension alignment. Workflow `output` steps can set `require_numeric_check: true` or `numeric_manifest: ...`; `wbo run finish` enforces pinned sources, target-report path identity, report/manifest hash consistency and passing checks before marking a run `completed`.

Completion uses the metric catalog archived at run start, with its hash in the verification receipt. Enable `require_authoritative_metrics_for_outputs` in workspace policy to require authoritative metric IDs on report outputs. Add `required_metric_ids` to a numeric-gated output to require specific figures. Markdown anchors are matched in visible lines after excluding leading YAML metadata, HTML comments and fenced code.

## Declarative plugins and workspace policy

Scaffold a new plugin repository with `wbo plugin init <path> --id <dept_id>` (guided by the built-in `plugin-authoring` Skill) and install read-only versioned baseline (`layer: baseline`) or department (`layer: department`) plugins from independent repositories with `wbo plugin install <path>`. Snapshots are archived under `.wbo/plugins/<id>/<version>/` and locked with Merkle tree hashes in `manifests/plugins-lock.json`. An optional `manifests/workspace-policy.yaml` defines mandatory baseline plugins, allowed version ranges and mandatory numeric report checks. Declarative plugins export namespaced metrics, Skills (`<plugin_id>:<skill>`), Workflows (`<plugin_id>:<workflow.yaml>`) and templates without executing arbitrary plugin code inside WBO; external authorized CLIs remain independent and are checked only for presence via `requires_tools`.

The optional [组织知识与学习插件安装与使用说明](examples/plugins/organizational-learning/README.md) explains the design, Agent-led installation and updates, when to call or skip the plugin, its qualitative and numeric-report workflows, isolated learning candidates, security boundaries, and evaluation approach. The [plugin source directory](examples/plugins/organizational-learning/) contains the declarative package. Copy the complete plugin directory (from the repository or bundled WBO resources) to an independent location outside the WBO checkout and workspace before installing it.


## Fact continuity and question guard

The optional task-local continuity ledger retains EntitySets, exact facts and evidence-bearing relations across turns. It recalculates intersections/differences from the current ledger and returns conditional results when a relation remains an assumption. It does not replace source registration or the pinned numeric report gate.

    wbo continuity start --task "activity cohort review" --client "claude-code" --session-id "<host-session-id>" -w "<workspace>"
    wbo continuity set-add set.json --ledger-id "<ledger-id>" -w "<workspace>"
    wbo continuity fact-add fact.json --ledger-id "<ledger-id>" -w "<workspace>"
    wbo continuity relation-add relation.json --ledger-id "<ledger-id>" -w "<workspace>"
    wbo continuity guard request.json --ledger-id "<ledger-id>" -w "<workspace>"
    wbo continuity answer-check answer.json --ledger-id "<ledger-id>" -w "<workspace>"
    wbo continuity show --ledger-id "<ledger-id>" -w "<workspace>"

The optional Claude Code adapter is documented in [Fact continuity v2](docs/fact-continuity-v2.md). WorkBuddy Desktop can install the [WBO Fact Continuity plugin](integrations/workbuddy/fact-continuity/README.md) from its plugin marketplace; plugin-level Hooks inject the task ledger on UserPromptSubmit and guard structured AskUserQuestion calls on PreToolUse. PostToolUse relation confirmation is opt-in and remains disabled until its answer payload is verified in a real client. Both adapters reuse the same WBO ledger and deterministic guard. Hook integrations are best-effort, not OS security boundaries. Use the returned ledger_id in each command. See the [agent guide and real-client acceptance checklist](templates/continuity/agent-guide.md) before production use.

## Workspace layout

- `inbox/`, `materials/`: unprocessed source files and preserved originals.
- `raw/`: extracted source text and assets; ignored by Git by default.
- `wiki/`: source-linked OKF v0.3 knowledge notes.
- `skills/`: reusable task expertise and judgment.
- `workflows/`: ordered procedures, approvals, and outputs.
- `templates/`: reusable document and workflow templates.
- `outputs/`: generated work products.
- `report-checks/`: version-controlled numeric validation manifests for decision-driving report figures.
- `.wbo/`: local configuration, backups, and append-only workflow run events.
- `manifests/`, `logs/`: local source inventory and ingestion receipts.

WBO init installs eight core Skills, three starter Skills, three example Workflows, and templates. It is additive and does not overwrite existing files. It adds ignore rules for local/private workspace data to the workspace .gitignore.

## Included Skills

Core: workspace-manager, material-ingest, knowledge-query, work-distill, asset-maintenance, workflow-runner, report-numeric-validation, plugin-authoring.

Starter examples: campaign-planning, test-case-generation, resource-management.

Export Skills into the discovery directory used by your AI client. The destination is configurable; WBO does not assume one client-specific path.

## Knowledge Compiler integration

GoogleCloudPlatform/knowledge-compiler is pinned as a Git submodule at a reviewed commit. WBO delegates PDF/Office extraction, OKF wiki search, lint, and correction to upstream scripts. Upstream code remains in its own submodule with its own Apache-2.0 license and notices.

## Safety and scope

This repository is public. Do not commit company source files, credentials, personal or employee data, raw business data, internal URLs, or confidential conclusions. Keep local source files and outputs in the workspace; raw/, inbox/, materials/, outputs/, manifests/, logs/, and .wbo/ are ignored by default.

WBO ingestion accepts an explicitly supplied local file. It can also ingest supported files in the workspace inbox with `--pending`; it does not crawl arbitrary directories or fetch arbitrary URLs. Workflow YAML is validated and logged but not executed by the CLI; the workflow-runner Skill interprets steps. The secret scanner is basic, not complete DLP. Hashes prove file identity, not source truth.


### Deterministic data quality and evidence delivery

Use `wbo data validate <manifest>`, `wbo data receipt <manifest>`, and `wbo report evidence-validate <manifest>` for source-version-bound quality rules, local SQL/result receipts, and conclusion evidence links. The example `media-buying-quality-workflow.yaml` requires joined delivery gates. See [Deterministic delivery verification](docs/delivery-verification.md). These checks verify declared data constraints, file identity and linkage, not external query execution or the semantic truth of conclusions.
