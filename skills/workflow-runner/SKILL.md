---
name: workflow-runner
description: Execute a saved WBO workflow with typed inputs, exact CLI commands, immutable snapshots, human approval and verified outputs.
metadata:
  version: "2.0.0"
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
