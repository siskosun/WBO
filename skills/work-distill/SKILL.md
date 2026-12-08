---
name: work-distill
description: Extract reusable knowledge, Skills, Workflows, and templates from completed work or a conversation.
metadata:
  version: "1.2.0"
  min_wbo_version: "0.3.2"
---
# Work Distill

Do not turn every conversation into a permanent asset. Retain only learning likely to be reused.

- Business or project fact -> wiki/entities, wiki/sources, or wiki/decisions.
- Reusable method or rule -> wiki/methods or wiki/concepts.
- Reusable expertise and judgment -> a Skill.
- Ordered recurring process with inputs, outputs, and checkpoints -> a Workflow.
- Reusable output structure -> a template.

Procedure:
1. Summarize the work outcome and identify durable learning.
2. Search for existing assets and avoid duplicate Skills or Workflows.
3. Decide whether the learning is a fact, method, Skill, Workflow, or template.
4. For a new knowledge note, use wbo note new with the matching type to create frontmatter, provenance, and an index entry. Then write the evidence-backed content.
5. Draft source-linked changes. A Skill must define when it applies, inputs, procedure, outputs, failure cases, and verification.
6. A Workflow must define purpose, version, inputs, ordered steps, approvals, outputs, and recovery conditions.
7. For material decision/synthesis conclusions, add optional `claims` entries with stable IDs, statuses, dates and evidence locators that quote or name an exact heading in the registered raw snapshot. Never invent page numbers or anchors.\n8. Run wbo validate and wbo lint; show diffs.
9. Obtain confirmation before replacing authoritative assets or committing.

A single successful case is not enough to promote a method as a generally effective rule. Mark unvalidated practices as draft or experimental.
