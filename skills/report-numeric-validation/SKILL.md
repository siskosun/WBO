---
name: report-numeric-validation
description: Create and run deterministic numeric checks for reports against source data, formulas, filters, units and report text.
metadata:
  version: "1.0.0"
  min_wbo_version: "0.4.0"
---

# Report Numeric Validation

Use this Skill whenever a report contains decision-relevant numbers that must be checked against source data. File hashes establish byte identity, not numerical correctness.

## Required procedure

1. Identify the final report and the original data files used to produce its key figures. Do not use the report itself as a source. If data comes from SQL or a dashboard, export the relevant result to CSV, TSV or XLSX and preserve the query, filters and extraction date separately.
2. Put the check manifest in report-checks/, not in the generated report. Use templates/report-numeric-check.yaml as the starting point.
3. Bind each source either to a registered source_id and version from manifests/source-registry.json or to a workspace-relative path with an explicit SHA-256 pin. Run wbo metrics list to inspect approved metric contracts; bind metric_id on checks whenever an authoritative metric exists so approved formulas, units, input roles and aligned filter dimensions are enforced.
4. Create one check for each decision-critical number. Each check must state:
   - a literal report anchor that appears before the number;
   - the number position after the anchor if more than one number follows;
   - the expected unit, decimal places and any justified tolerance;
   - the source column, exact filters and explicit aggregation for every source input;
   - an explicit formula using only input names and +, -, *, / operators.
5. Include every dimension that changes the meaning of the number, such as game, period, platform, currency, cohort, event type and gross/net basis. Use expected_rows when the selected row count is known. A zero-row selection is an error, never an implicit zero.
6. Run wbo report validate report-checks/<name>.numeric.yaml. Resolve every mismatch by checking the source selection, formula, report text and unit. Do not automatically edit the report to make it pass.
7. Run wbo validate before delivery. It also checks all *.numeric.yaml and *.numeric.yml manifests under report-checks/ and outputs/.

## Supported inputs and reports

- Source tables: CSV, TSV and XLSX. XLSX source definitions must explicitly name the worksheet.
- Report files: Markdown, TXT, DOCX, PPTX, PDF and XLSX.
- Office and PDF extraction requires the extract extra: pip install "wanba-business-os[extract]".
- Formula calculations use decimal arithmetic. Formula expressions are deliberately limited; do not use Python code, SQL or arbitrary function calls in the manifest.

## Failure handling and limits

- Missing source files, changed pinned hashes, unknown columns, empty selections, unexpected row counts, invalid numeric cells, ambiguous report anchors, unit mismatches and value differences fail validation.
- If an anchor occurs more than once, set its 1-based occurrence. If multiple numbers follow one anchor, set the 0-based number_index. Do not rely on an implicit first match.
- An unpinned source produces a warning. Pin the source before treating the result as reproducible.
- Validation proves only that the explicitly checked report values match the declared source files, filters and formulas. It does not prove that the source query is complete, that business definitions are correct, or that every material number in the report has a check. Review those independently.
- Scanned PDFs without extractable text cannot be checked by this mechanism. Use a text-based source or an OCR-reviewed report before relying on the result.
- Keep private source files and reports in the private workspace. Never commit company data to the public WBO repository.


For workflows with joined gates, also prepare the run's resolved .quality.yaml and .evidence.yaml manifests. Use registered source ID + version for numeric sources and the same sheet/encoding/delimiter in the quality manifest. Link conclusion blocks to numeric check IDs or pinned source/claim locators. Run wbo data validate and wbo report evidence-validate. A passing linkage does not prove semantic correctness. Query execution metadata is self-reported; WBO provides no independent verification interface.
