---
name: asset-maintenance
description: Review and maintain WBO knowledge notes, Skills, Workflows, and templates; identify stale, duplicate, or conflicting assets.
metadata:
  version: "1.4.0"
  min_wbo_version: "0.3.2"
---
# Asset Maintenance

1. Run wbo scan and inspect source-manifest changes. Run wbo review list; pending source-version reviews require explicit human resolution. Preserve historical references when they remain applicable.
2. Run wbo validate --check-secrets and wbo lint. Treat secret scan results as leads for manual review, not complete DLP.
3. Run wbo skills check to compare workspace Skills with the WBO built-in versions.
4. For a changed Skill, run wbo skills update <name> to inspect the diff. This is preview-only. After reviewing and obtaining confirmation, run wbo skills update <name> --apply. WBO creates a local backup before replacing the Skill.
5. Review stale_after dates, broken links, duplicate assets, contradictory claims, and outdated references.
6. Different observation windows, populations, or business scopes are not automatically contradictions.
7. For every proposed change, record the current asset, evidence, proposed replacement, affected references, and preserved history.
8. Use semantic versioning for Skills and Workflows: patch for corrections, minor for backward-compatible capabilities, major for changed behavior or compatibility.
9. Show the Git diff. Never overwrite historical sources or silently promote unverified AI output.
10. Obtain user confirmation before committing substantive changes.

Git is the version history for curated knowledge, Skills, Workflows, and templates. Runtime logs, raw files, and private data remain outside Git.
