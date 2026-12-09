# Deterministic delivery verification

This extension checks declared local artifacts. It is not a data warehouse, query executor, identity provider, Agent runtime, or semantic quality grader. The public repository and tests use synthetic examples. Real data and query metadata belong in a separate private workspace. Do not put credentials in manifests.

## Quick start

1. Ingest the exported source file using the existing source registry. Preserve the SQL file in the private workspace.
2. Copy templates/query-receipt.yaml. Set the result source ID and registered version and the workspace-relative SQL path. Omit sql_sha256 on initial registration; run wbo data receipt <manifest> -w <workspace> to compute it. Pin that digest and re-run with --require-pin.
3. Copy templates/data-quality-check.yaml. Use the same registered source versions and table interpretations as the numeric manifest. Define the expected dimensions and rules appropriate to the actual dataset grain.
4. Run wbo data validate <manifest> -w <workspace>. Add --require-query-receipts when receipts are required.
5. Prepare the report and numeric manifest using the existing numeric validation procedure. Bind authoritative metric IDs where defined; do not invent company metrics.
6. Copy templates/report-evidence.yaml; declare the exact report, numeric manifest and visible conclusion blocks. Run wbo report evidence-validate <manifest> -w <workspace>. It recomputes numeric checks, not a supplied PASS receipt.
7. For joined delivery, use media-buying-quality-workflow.yaml. Start the run, read the resolved output and manifest paths, prepare the files, record the output step, and finish. The workflow does not execute SQL.

    wbo run start media-buying-quality-workflow.yaml -w WORKSPACE
    wbo run next RUN_ID -w WORKSPACE
    wbo run step RUN_ID deliver_report --status started -w WORKSPACE
    # Prepare the report and manifests at the resolved paths.
    wbo run step RUN_ID deliver_report --status completed -w WORKSPACE
    wbo run finish RUN_ID --status completed -w WORKSPACE

New commands emit UTF-8 JSON with schema_version, ok, status, errors (code and message), and applicable results. Exit 0 = passed, 1 = declared check mismatch, 2 = invalid configuration, inaccessible input or command error. Argument-parser usage errors use stderr. Existing commands retain their contracts. wbo validate also scans *.quality.yaml, *.receipt.yaml and *.evidence.yaml (including .yml) under report-checks/ and outputs/.

## Quality schema (version 1)

Sources are keyed by an alias, with required source_id and version. Optional fields: sheet (required for an Excel source), encoding and delimiter for CSV/TSV, and query_receipt (workspace-relative receipt manifest). Every declared alias must have at least one check. Sources use the shared numeric source loader. The registered original and extraction hashes must match.

Each check has unique id, type and source alias.

| Type | Fields | Interpretation |
|---|---|---|
| required_columns | columns | Listed columns exist. The shared reader rejects duplicate or empty headers. |
| column_type | column, expected_type | All parsed non-empty cells match string, integer, decimal, date, datetime or boolean; blanks fail. Decimal must be finite; integer must be integral; date is YYYY-MM-DD or a date object; datetime is ISO or an Excel datetime; boolean accepts true/false/0/1. |
| not_null | column | Cells are not null or whitespace-only. |
| unique_by | columns | Composite key is non-empty and unique using shared textual normalization. |
| allowed_values | column, values | Every value is in the declared set. |
| range | column, min and/or max | Finite Decimal values within inclusive limits. |
| row_count | min and/or max | Parsed row count within inclusive non-negative integer limits. |
| required_partitions | columns, values | Every declared dimension tuple occurs in the exported file. Not an independent database partition check. |
| max_date | column, min_date | All parsed date cells are valid and maximum date is at least the declared minimum. Not proof of extraction time or freshness of every row. |

Samples report up to 20 one-based parsed data-row indices, not physical file lines; raw cell values are not copied into failure samples. Empty tables fail row-level checks rather than passing vacuously. Cross-source calculations and reconciliations remain in the numeric validator; there is no second formula engine. WBO cannot infer intended business scope or guarantee that all necessary rules were declared.

## Query receipt schema

The query mapping requires a workspace-relative SQL file. sql_sha256 is optional when recording its current identity and mandatory when used by a quality gate. Optional parameters must be JSON-compatible; source_tables and partitions are lists of strings; job_id and extracted_at are text (quote timestamps). The result mapping contains source_id and version.

WBO recomputes file hashes and reads the registered result creation time as ingested_at. It labels local file identities wbo_integrity_verified and query execution metadata agent_reported. No input field assigns an evidence level. external_execution_verified is always false; no independent ODPS execution interface is introduced. A SQL hash is not proof that the SQL ran or produced the result.

## Evidence schema

Declare report.path and optional report.sheet (must match numeric report view), numeric_manifest and a non-empty claims list. Each claim has a unique ID, statement, target.block_text and non-empty evidence list. The target contains the statement and matches an extracted report block after whitespace normalization. A repeated block fails unless a 0-based block_index or 1-based occurrence is explicitly specified. Markdown frontmatter, comments and fenced code are excluded by the shared text extractor. Extraction is limited to supported text layers, not OCR or visual semantics.

Evidence types:

- numeric_check: passing check_id in the declared numeric manifest, recomputed by WBO.
- source: source_id, version and locator containing raw_heading and/or quote in the registered extraction. Original and extraction hashes are checked.
- wiki_claim: note_path under wiki/, note_sha256 and claim_id. The pinned note must contain a unique current or historical claim, valid registered references and source locators. Disputed or superseded claims are rejected.

Successful linkage is labelled evidence_linkage_passed with semantic_correctness set to not_assessed. A citation may exist without entailing the statement. Coverage of undeclared material conclusions is not inferred. Existing wiki claim schema is unchanged.

## Joined workflow delivery

Output steps may enable require_data_quality_check and data_quality_manifest, require_evidence_check and evidence_manifest, and require_query_receipts (requires quality gate). Both new gates require numeric verification. Manifest paths are workspace-relative under outputs/ or report-checks/, with .quality.yaml or .evidence.yaml suffixes (or .yml). Prefer outputs/ for run-scoped paths. Paths are resolved, collision-checked and frozen at run start. Existing numeric-only workflows keep working.

At finish, WBO recomputes numeric checks against the run metric snapshot. Quality and numeric source sets must match by registered ID, version and table view (including Excel sheet or CSV/TSV parsing settings). Each declared numeric source must actually be used by a numeric check; declaring an unused table beside literal-only calculations is not sufficient. The evidence manifest must reference this run's numeric manifest and checked report, not another passing receipt. Required query receipts must refer to the matching quality source version. WBO archives the checked manifests, records their digests and rechecks file identities before recording completion. Failed gates leave the run unfinished.

These are local checks, not an independent attestation environment. Same-user filesystem access, an unkeyed run log and locally authored declarations cannot establish sender identity, prevent deliberate rewriting of the whole workspace or certify business correctness. No human approvals, live business tests, model evaluations, external query verification, production writes or executable plugins are added.

### Reading tables and locating evidence

CSV and TSV readers keep records with explicit empty fields and skip empty physical lines. Malformed quoting is a parsing error. Excel data in a column beyond the last header is an error with a cell address. Integer identifiers keep their full precision. Encoding aliases such as `UTF_8_SIG` and `utf-8-sig` describe the same table view.

Report checks exclude fenced code inside Markdown quotes and lists. A source locator that specifies a heading resolves to a unique heading in the registered extraction. A quote paired with that heading must occur in its section, including subsections. A quote on its own searches the pinned extraction. A current wiki claim with pending review on a supporting source fails the evidence check. Explicit historical claims retain their pinned sources and report the review status of those versions.

### Correcting a rejected report

If the report bytes still match the completed step, correct the manifests and retry `run finish`. If the report itself needs to change, use `run next` to see its step ID in `retryable_outputs`. Restart that output with `run step RUN_ID STEP_ID --status started`, correct the report and record it again with `--status completed`. The step history retains both attempts. Later steps must run again, including any required human approval. Earlier steps keep their completed results.

The completion receipt gives the archive path and SHA-256 for each checked manifest. New archives use the step's position in the frozen workflow so labels that differ only by case can safely coexist. Readers should open the recorded `manifest_snapshot_path` for each receipt, including receipts from older runs.
