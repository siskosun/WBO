# Changelog

## Unreleased

## 0.6.0 — Drool-Proof Edition

- Add task-local fact ledgers, scoped briefs, revision history and evidence-backed calculations. Read past publications by revision while keeping superseded inputs out of current answers.
- Add WorkBuddy integration, optional account and threshold checks, and examples for answering structured business questions.
- Invalidate old question credentials on unreadable submissions, check pinned raw files and reduce false interruptions for unrelated questions.
- Keep routine context compact and verify the selected session without replaying every archived ledger.

- Share tabular source loading and report text extraction between validators while preserving numeric and action-artifact behavior.
- Add source-version-pinned declarative data quality rules and query-file receipts; execution metadata remains Agent-reported.
- Add report evidence manifests linking visible conclusions to passing numeric checks, registered source locators or pinned wiki claims.
- Freeze quality/evidence manifest paths at run start, require identical registered source versions and table interpretations at delivery, and archive verified manifests. Existing numeric-only workflows remain supported.
- Add synthetic media buying regression scenarios, Agent templates and a joined workflow example.
- Fix table completeness, long identifiers, equivalent CSV encodings, Markdown code exclusion, section-scoped citations and wiki claim freshness during report verification.
- Archive verified manifests together using portable step ordinals. Allow a rejected report to be corrected in the same run with an explicit output retry and fresh downstream checks.
- Emit CLI JSON as UTF-8 and show the Feishu registration helper and individual verification commands in `wbo guide`.

## 0.5.2

- Let workflow outputs require a JSON object with typed fields and bind review artifacts to a completed output's path and SHA-256.
- Apply both checks to the organizational learning plugin before approval.

## 0.5.1

- Add `wbo plugin init <destination> --id <plugin_id>` to scaffold ready-to-validate declarative department and baseline plugin repositories outside workspaces and the public checkout.
- Add the built-in `plugin-authoring` core Skill and `templates/plugins/metrics.yaml` reference template to guide autonomous Agent plugin authoring and human metric governance sign-off.

## 0.5.0

- Enforce numeric report verification as a hard delivery gate on `wbo run finish` when workflow outputs declare `require_numeric_check` or `numeric_manifest`, binding report, manifest and pinned-source digests in the hash-chained run log.
- Deduplicate horizontally merged cells and nested tables when extracting Word (`.docx`) report blocks.
- Bind `.numeric.yaml` sources directly to registered `source_id + version` archives, surface stale report manifests in `wbo review list`, and tokenize numeric formula literals directly to `Decimal` without `float` truncation.
- Add authoritative metric contracts (`wbo metrics`) locking approved formula structure, units, input roles and cross-input filter alignment to prevent inverted ratios or dimension drift.
- Add declarative versioned plugins (`wbo plugin`), Merkle tree lockfiles (`manifests/plugins-lock.json`), workspace baseline policies (`manifests/workspace-policy.yaml`), namespaced Workflow/Skill resolution and per-run plugin asset archiving.
- Protect global client Skill exports across multiple workspaces and preserve user-modified exported files.
- Verify bundled resources and true offline wheel installation (`--no-index --no-deps`) in `scripts/verify_wheel.py`.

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
