# Knowledge Compiler Integration

GoogleCloudPlatform/knowledge-compiler is pinned as a Git submodule at vendor/knowledge-compiler. Initialize it with:

    git submodule update --init --recursive

WBO delegates these operations to the pinned upstream scripts:

- Source extraction: scripts/extract_source.py, called by wbo ingest for PDF, PPTX, DOCX, XLSX, and CSV files.
- Knowledge search: scripts/vault_query.py, called by wbo query.
- OKF vault validation and lint: scripts/vault_lint.py, called by wbo lint.
- Knowledge correction: scripts/vault_correct.py, called by wbo correct. Preview is the default; applying a correction requires --apply and an explicit --stale claim.

WBO supplies workspace setup, source staging, provenance, note scaffolding, local Skill management, and workflow run records. Semantic compilation and synthesis remain Agent tasks guided by the Material Ingest and Work Distill Skills.

The upstream submodule retains its own Apache-2.0 license and notices. Keep the submodule pinned to a reviewed commit. Update it deliberately, review upstream changes and license notices, then run the full WBO and upstream test suites.
