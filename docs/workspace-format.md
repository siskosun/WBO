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
- action: host-executed tool or Agent instruction that declares and validates its artifacts before the next step.
- output: workspace-relative output path.

WBO validates workflow definitions and records hash-chained execution events. Inputs can be text, number, boolean, JSON, path or secret; required values must be supplied. At run start WBO freezes the definition and path inputs, records script hashes and resolves per-run output locations under outputs/runs/. The AI Agent interprets the workflow; WBO does not execute arbitrary YAML commands. Use `wbo run anchor` to export the current chain tip; periodically commit that checkpoint to a Git-tracked private audit file. The hash chain itself is unkeyed and is not tamper-proof without an external checkpoint.

### Action steps and artifact handoff

An `action` declares an `executor`, optional `args`, and one or more required, named `artifacts`. The executor is either `{kind: tool, name: authorized.tool}` or `{kind: agent, instruction: ...}`. The host interprets the instruction or calls the authorized tool. Arguments use `{input: NAME}`, `{artifact: STEP.ARTIFACT}`, or `{literal: JSON_VALUE}`. A path input points to its frozen snapshot. Artifact arguments resolve to the accepted file in the same run and carry `artifact_id`, `path`, `format`, and `sha256`. Action arguments may refer to non-secret workflow inputs.

The following workflow can run with the Agent and a local CSV containing the headings `period,item_id,amount`. Save it as `workflows/verified-table.yaml` and start it with a workspace-relative input path and period.

```yaml
id: verified-table
name: Verified table handoff
version: "1"
description: Validate a workspace table and summarize the accepted rows.
inputs:
  - {id: source, type: path, required: true}
  - {id: period, type: text, required: true}
steps:
  - id: extract
    type: action
    executor:
      kind: agent
      instruction: Copy the CSV at args.source to the staging path for rows.
    args:
      source: {input: source}
    artifacts:
      rows:
        format: csv
        checks:
          required_columns: [period, item_id, amount]
          min_rows: 1
          unique_by: [period, item_id]
          column_equals:
            period: {input: period}
  - id: summarize
    type: action
    executor:
      kind: agent
      instruction: Read args.table.path and write a JSON object with period, row_count, total and evidence.
    args:
      table: {artifact: extract.rows}
      period: {input: period}
    artifacts:
      summary:
        format: json
        checks:
          required_fields: {period: string, row_count: integer, total: number, evidence: array}
          field_equals:
            period: {input: period}
          artifact_refs: evidence
```

For example, provide a CSV with `2026-11,A,10` and `2026-11,B,15`. The JSON summary can record 2 rows and a total of 25. Set `evidence` to an array containing the `artifact_id` and `sha256` from `args.table`.

| Format | Supported checks |
| --- | --- |
| CSV | `required_columns`, `min_rows`, `unique_by`, and `column_equals`. A unique key with an empty component fails. `column_equals` uses exact text and accepts a text input or a text literal. CSV files may have a UTF-8 BOM. |
| JSON | `required_fields`, `field_equals`, `source_refs`, `artifact_refs`, and `output_ref`. The root is an object. Field types are `string`, `integer`, `number`, `boolean`, `object`, `array` and `null`. Equality checks accept scalar input or literal references and compare type and value. |
| References | `source_refs` names an array of registered source references with `id`, `version` and `resource`, plus optional `raw_resource`. `artifact_refs` names an array of `artifact_id` and `sha256` pairs. Each pair must match an accepted artifact explicitly declared in the current step's arguments. |

A JSON artifact's `output_ref` check binds two fields to a completed output in this run. For example, `output_ref: {step: deliver_output, path_field: deliverable_path, sha256_field: deliverable_sha256}` compares both fields with the path and digest recorded by the earlier required output step. WBO rechecks the file digest when accepting the action result.

An output path ending in `.json` can set `required_json_fields: {conclusion: string, evidence: array}`. WBO validates the UTF-8 JSON object and declared fields before recording the digest of the validated bytes. If validation fails, correct the file and submit completion again.

Use `wbo run next` for the current step. A successful `wbo run step --status started` returns `attempt` and each `stage_path`. A later `run next` query returns the same paths for the active attempt. Create the stage directory as needed. Submit with `wbo run result <run_id> <step_id> --attempt <token> --status succeeded`. Use `--status failed` and `--summary` for a confirmed execution failure. An optional `--tool-receipt` records the host's tool receipt ID.

An accepted result publishes a separate snapshot and records hashes of the file bytes. All declared files must pass before the completion event publishes any of them. A rejection returns exit code 1 and JSON containing `issues`, and closes the attempt. Repeating the latest recorded submission returns its original result. A new attempt receives a fresh token and staging directory. The next step and final completion check accepted file hashes. Run responses for action workflows use UTF-8 JSON. Use `run finish --status completed` once `run next` reports `ready_to_finish`.

## Integrity checks

`wbo scan` and `wbo validate` use size/mtime metadata caches for fast routine checks. Use `wbo scan --deep` and `wbo validate --deep` to recompute source hashes. Fast checks can miss an adversarial same-size replacement with a restored modification time; deep mode is the integrity check. Default workspace search excludes raw/ snapshots; explicitly use `wbo search <query> --scope raw` to search raw material, where older source versions are labeled superseded. User-approval steps require a separate interactive approval for the current attempt and cannot be skipped. Completing an output step requires an actual file; finishing a run rechecks recorded output hashes. This is a local audit mechanism, not strong authentication against a process with the same filesystem permissions.

## Obsidian reading

Use `wbo init <workspace> --obsidian` to add an Obsidian reading preset. The preset enables standard relative Markdown links and hides WBO operational/source folders from the file explorer. Existing app settings and ignore filters are preserved; this option does not rewrite knowledge frontmatter. `wbo validate` warns about `[[wikilinks]]` outside fenced code blocks because those links are not checked by WBO's Markdown link validator. The preset is opt-in and does not affect ordinary workspaces.

Example claim frontmatter (replace the example source identifiers with references already present in `sources`):

```yaml
claims:
  - id: claim-pricing-2026q2
    statement: "Standard plan price is 120 dollars"
    status: current
    valid_from: "2026-06-01"
    valid_to: null
    recorded_at: "2026-06-03"
    evidence:
      - source_id: "src-0123456789abcdef0123456789abcdef"
        version: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        locator:
          raw_heading: "## Pricing"
          quote: "Standard plan price is 120 dollars"
```


## Report numeric checks

Store manifests in `report-checks/` and use `templates/report-numeric-check.yaml`. WBO creates this folder during workspace initialization; its manifests are intended to be version-controlled separately from generated reports. A manifest declares the report, source tables and individual checks. Sources must be workspace-relative CSV, TSV or XLSX files. Pin source SHA-256 values to prevent unnoticed data changes. An unpinned source produces a warning but can still be used for an initial calculation; add the returned digest and rerun before treating the check as reproducible. Each source-table input defines a column, exact equality filters and an explicit aggregation; an expected row count can be supplied to catch unexpected filter results. XLSX source definitions must name the worksheet explicitly. Formulas use Decimal arithmetic and support only numeric literals, input names, parentheses and +, -, * and /.

A check uses a literal report anchor. If more than one number follows it, set `number_index`; if the anchor repeats, set its 1-based `occurrence`. Every check must declare an expected unit and decimal places. Tolerance is optional and defaults to zero. Supported reports are Markdown, TXT, DOCX, PPTX, PDF and XLSX. Office/PDF support requires the `extract` extra. `wbo report validate <manifest>` checks one manifest; `wbo validate` automatically checks manifests in `report-checks/` and `outputs/`.

Passing means only that the selected report values equal the declared calculation over the selected source rows. The validator checks only figures declared in the manifest; it does not discover every number in a report. It does not validate SQL/query completeness, business definitions, omitted dimensions or figures that have no check. A human must review those assumptions.

The report-number-validation Skill requires WBO 0.4.0 or newer. A manifest with a missing unit fails validation rather than silently skipping the unit check. Sources in `.numeric.yaml` may also bind an ingested `source_id` and `version` from `manifests/source-registry.json`, and checks may bind an authoritative `metric_id` from `metrics/` or an active plugin to enforce approved formulas, input roles and aligned filter dimensions. Workflow `output` steps can set `require_numeric_check: true` or `numeric_manifest: <path>` so `wbo run finish` blocks completion unless the exact deliverable passes pinned numeric verification.

Markdown checks locate numbers in visible text and table lines. Leading YAML metadata, HTML comments, and fenced code blocks are excluded from anchor matching.

Set `require_authoritative_metrics_for_outputs: true` in `manifests/workspace-policy.yaml` to require numeric checks and authoritative metric IDs on its report outputs. An output step with a numeric manifest can also declare `required_metric_ids` as a list of identifiers. Every check must then bind an approved metric and every listed metric must pass. The delivery rules set at run start take precedence over the manifest's own `require_metrics` setting.

Completion uses the metric catalog archived at run start and records its hash as `metrics_catalog_sha256` in the numeric receipt. Newly started runs use the updated catalog after a metric or plugin change. Standalone `wbo report validate` checks against the current workspace catalog. On a legacy run with no metric snapshot, plain calculations can finish, and checks that need an authoritative metric require a new run.

## Declarative plugins and metric catalogs

Use `wbo plugin install <directory>` to install a declarative plugin containing `plugin.yaml` (`templates/plugins/plugin.yaml`), optional `metrics/`, `skills/`, `workflows/` and `templates/`. Installed snapshots are stored read-only under `.wbo/plugins/<id>/<version>/` and tracked in `manifests/plugins-lock.json` with deterministic Merkle tree hashes. Baseline plugins (`layer: baseline`) define `canonical.*` or `<id>.*` metrics and cannot be disabled; department plugins (`layer: department`) define `<id>.*` metrics and namespaced `<id>:<skill>` / `<id>:<workflow.yaml>` assets. Optional `manifests/workspace-policy.yaml` (`templates/workspace-policy.yaml`) enforces required baseline plugins, allowed version bounds and mandatory numeric checks on report outputs. Use `wbo skills export --include-plugins` to export active plugin Skills as `wbo-<plugin>-<skill>` without overwriting unmanaged directories, exports from other workspaces or locally edited files.


## Data quality, query receipts, and report evidence

See [delivery-verification.md](delivery-verification.md) for version-1 schemas, rule semantics, source/table-view binding, and output gate settings. New *.quality.yaml, *.receipt.yaml and *.evidence.yaml manifests are declarations, not executable plugin assets. Use run-scoped paths under outputs/ for generated reports and private receipts; do not commit sensitive SQL or execution metadata. Existing numeric and wiki claim formats remain supported.
