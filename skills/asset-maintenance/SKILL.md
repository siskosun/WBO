---
name: asset-maintenance
description: Review and maintain WBO knowledge notes, Skills, Workflows, and templates; identify stale, duplicate, or conflicting assets.
metadata:
  version: "1.2.0"
---
# Asset Maintenance

1. Run wbo scan and inspect source-manifest changes.
2. Run wbo validate --check-secrets and wbo lint. Treat secret scan results as leads for manual review, not complete DLP.
3. Run wbo skills check to compare workspace Skills with the WBO built-in versions. This is read-only; do not overwrite local edits automatically.
4. Review stale_after dates, broken links, duplicate assets, contradictory claims, and outdated references.
5. Different observation windows, populations, or business scopes are not automatically contradictions.
6. For every proposed change, record the current asset, evidence, proposed replacement, affected references, and preserved history.
7. Use semantic versioning for Skills and Workflows: patch for corrections, minor for backward-compatible capabilities, major for changed behavior or compatibility.
8. Show the Git diff. Never overwrite historical sources or silently promote unverified AI output.
9. Obtain user confirmation before committing substantive changes.

Git is the version history for curated knowledge, Skills, Workflows, and templates. Runtime logs, raw files, and private data remain outside Git.
