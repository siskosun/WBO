# Architecture

WBO is a local workspace, Python CLI, and set of Agent Skills. The AI client supplies model access and orchestration; WBO does not implement a model runtime or hosted backend.

- raw/: immutable extracted source copies and assets; excluded from Git by default.
- wiki/: compiled OKF v0.3 knowledge notes and indexes.
- skills/: reusable task methods and judgment.
- workflows/: ordered steps, inputs, approvals, and outputs.
- templates/: reusable output structures.
- .wbo/: local runtime configuration and append-only workflow run events.
- manifests/: local source inventory and ingestion receipts.

The WBO CLI provides deterministic hashing, source ingestion, search, validation, Skill export, and Workflow run logging. Knowledge Compiler provides Office/PDF extraction, OKF wiki search, lint, and correction preview/apply.

No server, database service, web UI, multi-user RBAC, or agent runtime is included. Department-specific connectors remain external and can be invoked by Skills through the user's existing authorized tools.
