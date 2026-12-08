# Changelog

## 0.4.0

- Add deterministic report numeric validation with source filters, aggregations, expected row counts, formulas, unit checks and report anchors; run manifests individually or through wbo validate.
- Add opt-in Obsidian app configuration without rewriting knowledge frontmatter.
- Add a Claude Code PreToolUse guard template for approval bypass commands and direct writes to protected WBO state.
- Record workflow approval risk level and impact in the hash-chained event stream.
- Add optional source-anchored claims with date, supersession, registry-reference and exact extraction-snapshot checks.
- Surface claims affected by source-version updates in review results.

## 0.3.2

- Match extraction caches by extractor identity and options; keep the default pointer on the latest full extraction.
- Record extraction statistics and persist extraction/validation failures.
- Include title, aliases, tags and description in weighted search while keeping snippets body-only.
- Add minimum WBO version checks, built-in Skill drift warnings and CLI documentation consistency tests.
