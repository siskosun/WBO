# Architecture

WBO is a local workspace, Python CLI, and set of Agent Skills. The AI client supplies model access and orchestration; WBO does not implement a model runtime or hosted backend.

- inbox/ and materials/: unprocessed files and preserved originals.
- raw/: immutable extracted source text and assets.
- wiki/: compiled OKF v0.3 knowledge notes and indexes.
- skills/: reusable task methods and judgment.
- workflows/: ordered steps, inputs, approvals, and outputs.
- templates/: reusable output structures.
- .wbo/: local runtime configuration, Skill backups, and append-only workflow run events.
- manifests/: local source inventory, versioned-source registry and ingestion receipts.
- AGENTS.md: persistent workspace contract generated from the canonical template; existing custom instructions are preserved.

The WBO CLI provides deterministic hashing, source staging and extraction, knowledge-note scaffolding with provenance, local search, version-review queue, validation, Skill discovery/export and diff/update with backup, Workflow snapshots and hash-chained run logging, and deterministic report numeric validation against source tables. Knowledge Compiler provides Office/PDF extraction, OKF wiki search, lint, and correction preview/apply.

Report numeric validation uses explicit YAML manifests, pinned source hashes, exact filters, Decimal formulas and literal report anchors. It checks declared values only and does not infer whether a query or business definition is correct.

Action steps hand off validated workspace artifacts through per-attempt results. The CLI resolves arguments and verifies accepted file hashes when a downstream action uses them. The AI client performs semantic compilation and interprets Workflow steps. WBO does not automatically generate factual conclusions or execute arbitrary YAML commands.

No server, database service, web UI, multi-user RBAC, or Agent runtime is included. Wheels bundle the Skills, Workflows, templates and pinned Knowledge Compiler scripts so end users do not need a source checkout or Git submodule. Declarative baseline and department plugins live in separate repositories, install as read-only versioned snapshots under `.wbo/plugins/`, and export namespaced metrics, Skills, Workflows and templates governed by `manifests/plugins-lock.json` and optional `manifests/workspace-policy.yaml`. Executable plugin validators are intentionally excluded from declarative plugins until an OS-isolated L3 sandbox is used; department-specific connectors remain external and are invoked by Skills through the user's existing authorized tools.


## Joined deterministic delivery verification

Data quality and numeric checks share the tabular reader and registry loader. Numeric and evidence-linkage checks share text extraction. Output gates use run-start-resolved manifest paths and recompute checks at finish. Quality and numeric sources must match by registered ID, version and table view; evidence references must belong to the checked report and numeric manifest of that run. Query execution metadata remains self-reported. See [delivery-verification.md](delivery-verification.md). No Agent runtime, external authorization or executable plugin export is added.
