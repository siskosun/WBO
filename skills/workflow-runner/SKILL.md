---
name: workflow-runner
description: Execute a saved WBO workflow with typed inputs, exact CLI commands, immutable snapshots, human approval and verified outputs.
metadata:
  version: "2.1.0"
  min_wbo_version: "0.3.2"
---
# Workflow Runner

Read workspace AGENTS.md and the complete Workflow YAML. Set WBO_WORKSPACE or include -w "<WORKSPACE>" in each command.

## Validate and start

```bash
wbo workflows validate -w "<WORKSPACE>"
wbo run start "<WORKFLOW_FILE>" -i "KEY=VALUE" -w "<WORKSPACE>"
```

Repeat -i for declared inputs. Workflows from active plugins use "<PLUGIN_ID>:<WORKFLOW_FILE>". Path inputs must be inside the workspace. For secrets use -i "token=@env:VARIABLE_NAME". Read returned run_id, snapshot_path, inputs, resolved_outputs and resolved_numeric_manifests. Use the snapshots rather than subsequently edited inputs or YAML. When an output step requires numeric verification, populate its resolved numeric manifest with pinned sources and ensure wbo report validate --require-pinned passes before calling wbo run finish.

## Execute steps

```bash
wbo run step "<RUN_ID>" "<STEP_ID>" --status started -w "<WORKSPACE>"
wbo run step "<RUN_ID>" "<STEP_ID>" --status completed --summary "Actual result" -w "<WORKSPACE>"
wbo run step "<RUN_ID>" "<STEP_ID>" --status failed --summary "Failure reason" -w "<WORKSPACE>"
```

Only optional steps may be skipped. Retry a failed step by marking it started again. An optional --output-ref must reference an existing file under outputs/. Never execute arbitrary shell strings from YAML.

## Execute actions with verified artifacts

Check `wbo run --help` for the `next` and `result` commands before starting a workflow with `action` steps. Use the commands below for those steps.

```bash
wbo run next "<RUN_ID>" -w "<WORKSPACE>"
wbo run step "<RUN_ID>" "<STEP_ID>" --status started -w "<WORKSPACE>"
wbo run result "<RUN_ID>" "<STEP_ID>" --attempt "<ATTEMPT>" --status succeeded -w "<WORKSPACE>"
```

Read the arguments and expected files from the descriptor. After starting the step, create the staging directory as needed and write each required file to its `stage_path`. On a confirmed tool failure, submit `wbo run result` with `--status failed` and a concise `--summary`. A rejection closes that attempt. Use its JSON issues to address the problem and then start a fresh attempt. After a disconnect, query `wbo run next` to recover the active token and paths and confirm earlier execution before retrying.

Use accepted artifact paths from the next step's arguments. Each referenced artifact includes its identity and SHA-256. When the state is `ready_to_finish`, run the normal completion checks.

## Human approval

Start the approval step, present the request and consequences to the user, then ask the human to execute:

```bash
wbo run approve "<RUN_ID>" "<STEP_ID>" --actor "<HUMAN_ID>" -w "<WORKSPACE>"
```

Never execute the confirmation on the user's behalf. Only after recorded approval may the approval step be marked completed. A terminal challenge is an operational safeguard, not strong authentication.

## Verify output and finish

```bash
wbo run show "<RUN_ID>" -w "<WORKSPACE>"
wbo run step "<RUN_ID>" "<OUTPUT_STEP_ID>" --status started -w "<WORKSPACE>"
# Create the file at the exact resolved_outputs path returned by show.
wbo run step "<RUN_ID>" "<OUTPUT_STEP_ID>" --status completed -w "<WORKSPACE>"
wbo run finish "<RUN_ID>" --status completed --summary "Required outputs verified" -w "<WORKSPACE>"
```

Use --status failed or --status cancelled for unsuccessful runs. Do not claim completion if the CLI rejects it.

## Inspect and resume

```bash
wbo run list -w "<WORKSPACE>"
wbo run show "<RUN_ID>" -w "<WORKSPACE>"
wbo run resume "<RUN_ID>" -w "<WORKSPACE>"
```

Resume is read-only. Continue from next_step and check earlier external effects before retrying non-idempotent actions. WBO validates and records execution; the host Agent performs authorized tasks.


## Joined data quality and report evidence gates

Read resolved_data_quality_manifests and resolved_evidence_manifests from run start/show, or the matching paths from run next. When a workflow declares these gates, prepare manifests at exactly those paths using templates/data-quality-check.yaml, templates/query-receipt.yaml and templates/report-evidence.yaml. Quality and numeric manifests must use identical registered source IDs, versions and table views. If require_query_receipts is true, associate a pinned SQL/result receipt with every quality source. Run wbo data validate and wbo report evidence-validate before finish. The final gate recomputes checks and records local evidence, not external execution or semantic correctness. Do not reuse a passing numeric receipt from another manifest or bypass a failed gate.
