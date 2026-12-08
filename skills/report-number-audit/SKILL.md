---
name: report-number-audit
description: Verify report numbers against version-pinned source data, explicit formulas, units, and exact rendered report fragments.
metadata:
  version: "1.0.0"
  min_wbo_version: "0.4.0"
---
# Report Number Audit

Use when a report contains material financial, operational, acquisition, retention, conversion, or other decision-driving numbers that can be tied to structured source data.

## Procedure

1. Identify the exact original data files and metric definitions. Ingest each source with wbo ingest; use the returned archived material_path and SHA-256. Do not use a mutable inbox file or an unregistered copy as the evidence source.
2. Create a sidecar YAML from templates/report-validation.example.yaml. Pin every input to the archived original path and exact source SHA-256.
3. Define each input locator:
   - CSV: 1-based data row after the header and exact column name.
   - XLSX: sheet name and cell address.
4. Define the calculation as a restricted arithmetic expression over named inputs. State the output unit, decimal places, and expected display using round-half-up.
5. Set report_anchor to an exact, unique fragment from the final report containing the expected displayed numeric value exactly once as a numeric token and the declared unit.
6. Run wbo report validate <spec.yaml>. Fix the report or evidence-backed specification for every failed check. Do not remove checks, widen tolerances, or alter rounding only to make the result pass.
7. Preserve the sidecar next to the report as its audit record. Re-run validation after editing the report or replacing any source file.

## Output and limitations

A passing check establishes agreement among the pinned source values, the stated formula, the expected formatted value, and the exact report fragment. It does not establish that source collection was correct, that the selected formula or unit definition is appropriate, or that an inference is causally valid. Record unresolved metric-definition or source-quality issues separately. The arithmetic expression is not Python and must not contain function calls or executable code. Numeric source cells must contain plain numeric values; define unit conversions explicitly in the expression.

## Failure cases

- Source path is not a registered archived original.
- Source SHA-256 differs from the registry or full source-version verification fails.
- Locator does not resolve to a numeric value.
- Formula uses an unknown input, unsupported syntax, division by zero, or invalid power.
- Expected display differs from the calculated result after the declared rounding.
- Report anchor is missing, duplicated, has more than one numeric token, contains a different value, or omits the declared unit.
- Optional XLSX/DOCX dependencies are unavailable.

## Verification

Treat a non-zero exit code from wbo report validate as a failed audit. Retain the complete JSON output with the report. Never claim that passing numeric checks proves the report as a whole is correct.
