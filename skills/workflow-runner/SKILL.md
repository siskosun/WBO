---
name: workflow-runner
description: Run a saved WBO workflow with explicit inputs, checkpoints, verification, and safe side-effect handling.
---
# Workflow Runner
Read and validate the requested workflow. Execute declared steps in order: agent_task, user_approval, local_script, tool_call, output. Never execute arbitrary shell strings from YAML; local scripts must be exact workspace-relative paths. Obtain approval for publishing, sending, deleting, purchasing, or production changes unless that exact scope was already authorized. Record actual completion and failures. Do not blindly retry non-idempotent actions.
