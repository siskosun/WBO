# Security and Data Handling

The WBO source repository is public. Keep company source files, credentials, personal data, employee data, raw business data, internal URLs, and confidential conclusions in a separate local workspace. Do not commit raw/, inbox/, materials/, outputs/, manifests/, logs/, or .wbo/ runtime state.

WBO ingestion accepts explicit local files or supported files in the workspace inbox via --pending. Originals and extractions are archived by source ID and content version, rather than overwritten. Validation checks the registered hashes. It does not crawl arbitrary directories or fetch arbitrary URLs. The workspace .gitignore excludes these local/private data folders by default.

Keep connector credentials in the existing authorized tool or local secret store; never place them in Skills, Workflows, logs, or Git. Workflow run logs should contain redacted summaries and safe input references, not source contents or secrets.

AI may draft changes but must not silently replace authoritative assets or erase history. Skill updates preview diffs and require an explicit apply flag; the prior local Skill is backed up. Workflow YAML is declarative and is not executed by the CLI. The workflow-runner Skill must inspect local scripts and obtain approval for external side effects. The interactive terminal challenge prevents ordinary flag-based self-approval, but is not strong human authentication. WBO does not sandbox the host Agent, prohibit direct OS writes, or protect against an adversarial process sharing the same user permissions. Correction is staged in a disposable wiki copy; only eligible existing notes can be written back, with backups.

Routine source validation and scanning use size/mtime caches for speed. They are not adversarial integrity checks; use --deep to recompute every source hash.

The secret scanner is a basic pattern check, not complete DLP. Review findings manually. wbo lint operates on a disposable wiki-only copy and excludes source archives and run/output files.

A terminal challenge does not authenticate a human. Configure the Agent client's deny rules for wbo run approve and wbo review resolve, and require a human to run them in a separate trusted terminal. Client-level command filters are defense in depth, not an OS boundary; a separate operating-system account or constrained execution environment is needed against a hostile process.
