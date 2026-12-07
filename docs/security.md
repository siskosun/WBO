# Security and Data Handling

The WBO source repository is public. Keep company source files, credentials, personal data, employee data, raw business data, internal URLs, and confidential conclusions in a separate local workspace. Do not commit raw/, inbox/, materials/, outputs/, manifests/, logs/, or .wbo/ runtime state.

WBO ingestion reads only an explicitly supplied local file path. External originals are copied to materials/; extracted text and assets are written under raw/. It does not crawl directories or fetch arbitrary URLs. The workspace .gitignore excludes these local/private data folders by default.

Keep connector credentials in the existing authorized tool or local secret store; never place them in Skills, Workflows, logs, or Git. Workflow run logs should contain redacted summaries and safe input references, not source contents or secrets.

AI may draft changes but must not silently replace authoritative assets or erase history. Skill updates preview diffs and require an explicit apply flag; the prior local Skill is backed up. Workflow YAML is declarative and is not executed by the CLI. The workflow-runner Skill must inspect local scripts and obtain approval for external side effects.

The secret scanner is a basic pattern check, not complete DLP. Review findings manually.
