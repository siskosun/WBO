---
name: learning-distill
description: Convert validated work outcomes and failure lessons into source-linked WBO knowledge and reviewed improvement proposals.
metadata:
  version: "0.1.0"
  min_wbo_version: "0.5.1"
---
# Learning Distill

## When to use

Use after a task has produced a meaningful result, correction, failed attempt, or reusable method. Use only when the work contains durable learning that is likely to improve future tasks.

Do not run after every conversation. Do not save routine outputs, temporary observations, speculative claims, or content already represented accurately in WBO.

## Inputs

Use the completed task, initial scope and assumptions, final deliverable, decision-challenge findings, human corrections, and available outcome evidence.

If the original sources or the final result cannot be inspected, state the limitation and keep any proposed learning unverified.

## Procedure

1. Summarize what changed in understanding or execution. Compare the initial task framing, evidence, draft conclusions, challenge findings, human corrections, and final result.
2. Run wbo search "<candidate learning>" -w "<WORKSPACE>" and, where useful, wbo query "<candidate learning>" -w "<WORKSPACE>". Read existing assets before proposing a duplicate.
3. Retain only learning with likely future value. If there is no durable learning, report No promotion candidate and stop.
4. Classify each candidate and choose the existing WBO carrier:
   - business fact or entity -> entity or concept note;
   - source-backed decision or historical judgment -> decision note;
   - reusable analytical method -> method or pattern note, with a separate Skill proposal only if it is operationally reusable;
   - ordered recurring process -> Workflow proposal;
   - deterministic metric formula or filter rule -> metric-contract proposal;
   - deterministic data constraint -> data-quality-rule proposal;
   - failure pattern -> failure/decision note plus a replay case or rule proposal;
   - unresolved assumption -> draft note or open question, never an active fact.
5. For a source-backed knowledge note, create an additive draft with the existing WBO command, using a supported note type:
   wbo note new "<title>" --type <source-summary|entity|concept|pattern|method|decision|synthesis> --source "<WORKSPACE_RELATIVE_SOURCE>" -w "<WORKSPACE>"
   Then fill the body using templates/knowledge-record.md. Preserve the WBO-generated frontmatter and source provenance. If the source is not registered, register it using the normal WBO ingest process first.
6. For a proposed change to an existing Skill, Workflow, metric contract, or data-quality rule, create a proposal using templates/rule-promotion.md. Identify the exact target asset and proposed diff; do not directly replace the authoritative asset.
7. For a repeatable failure or known trap, prepare a synthetic or properly de-identified replay case using templates/replay-case.md. Pin source versions and freeze the information available at the original decision time.
8. Mark every new item as draft, experimental, or candidate until it has independent validation. One successful case is not enough to promote a general method. One failure is not enough to establish a universal rule.
9. Require a human owner to review the source, applicability boundary, independent replay results, and proposed diff before promotion. Preserve rejection reasons as well as accepted changes.
10. After approval, follow the owning WBO asset's normal update and validation process. For metrics, run wbo metrics validate; for Workflows, run wbo workflows validate; for the workspace, run wbo validate. Keep regression cases so future changes can be checked.
11. Report what was created, what remains a candidate, what was not retained, and what independent test is still required.

## Promotion gate

A candidate may be proposed for activation only when it has:

- traceable source evidence and a pinned version where applicable;
- a clearly stated trigger and applicability boundary;
- known counterexamples or invalidation conditions;
- an independent replay or test result appropriate to the claim;
- an identified human owner and recorded approval.

A deterministic rule may be promoted to an existing WBO metric or data-quality contract only if the check is machine-verifiable and its expected behavior is explicit. Semantic judgments and causal reasoning must remain review guidance, not be disguised as deterministic validators.

## Prohibitions

- Do not save every conversation or every generated report.
- Do not convert model-generated claims into facts without source evidence.
- Do not automatically change a draft note to authoritative status.
- Do not automatically modify, overwrite, commit, or publish existing Skills, Workflows, metrics, or other authoritative assets.
- Do not infer employee understanding from approval clicks or from whether a person accepted an AI suggestion.
- Do not put private source data, credentials, employee information, or confidential reports in the public plugin repository.
