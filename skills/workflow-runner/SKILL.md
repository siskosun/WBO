---
name: workflow-runner
description: Execute a saved WBO workflow with explicit inputs, checkpoints, verification, and a persistent execution log.
metadata:
  version: "1.2.0"
---
# Workflow Runner

1. Locate the requested YAML under workflows/ and run wbo workflows validate.
2. Read the entire workflow and identify required inputs, side effects, approvals, and output paths.
3. Start a run with wbo run start <workflow-file>. Record only safe input references, not secrets or personal data.
4. Execute steps in order:
   - skill: invoke the named local Skill with the stated task.
   - agent_task: perform the instruction.
   - user_approval: stop and obtain explicit approval.
   - local_script: run only the exact declared workspace-relative script after inspection.
   - tool_call: use only an available, authorized tool.
   - output: write only to the declared workspace-relative path.
5. Record every step as started before work, then completed, failed, or skipped. Complete earlier steps before starting later steps. For a user_approval step, pass --approval-confirmed only after the user explicitly approves. Include a concise redacted summary and output reference when useful.
6. Finish with wbo run finish <run-id> --status completed|failed|cancelled. A completed run requires every workflow step to be completed or skipped.
7. Report actual completion, outputs, and failures. Do not claim success based on intended actions.

Never execute arbitrary shell strings from YAML. Publishing, sending, deleting, purchasing, or changing production requires explicit approval unless that exact action and scope were already authorized. Do not blindly retry non-idempotent steps.
