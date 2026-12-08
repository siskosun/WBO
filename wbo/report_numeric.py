from __future__ import annotations

import ast
import csv
import io
import re
import tokenize
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path

import yaml

from .metrics import enforce_metric_contract, load_metrics_catalog
from .source_registry import find_source, find_version, load_registry, verify_version
from .util import safe_path, sha256_file

MAX_FILE_BYTES = 100 * 1024 * 1024
AGGREGATIONS = {"sum", "avg", "min", "max", "count", "count_distinct", "first"}
NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])(?:\([0-9,]+(?:\.[0-9]+)?\)|[+\-\u2212]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"
)


def _decimal(value, label):
    if value is None or isinstance(value, bool):
        raise ValueError(f"{label} is not a numeric value: {value!r}")
    text = str(value).strip().replace(",", "").replace("\u2212", "-")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} is not a numeric value: {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"{label} must be finite: {value!r}")
    return number


def _filter_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, Decimal)):
        try:
            return format(Decimal(str(value)).normalize(), "f")
        except InvalidOperation:
            pass
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value).strip()


def _headers_and_rows(path, config):
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        encoding = config.get("encoding", "utf-8-sig")
        delimiter = config.get("delimiter", "\t" if suffix == ".tsv" else ",")
        if not isinstance(encoding, str) or not isinstance(delimiter, str) or len(delimiter) != 1:
            raise ValueError(f"Invalid CSV encoding or delimiter for {path.name}")
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            try:
                headers = next(reader)
            except StopIteration:
                raise ValueError(f"Source file is empty: {path.name}") from None
            headers = [str(item).strip() for item in headers]
            if not headers or any(not item for item in headers) or len(headers) != len(set(headers)):
                raise ValueError(f"Source has empty or duplicate column names: {path.name}")
            rows = []
            for line_number, values in enumerate(reader, start=2):
                if not values or all(not str(item).strip() for item in values):
                    continue
                if len(values) != len(headers):
                    raise ValueError(f"Row {line_number} has {len(values)} fields; expected {len(headers)}")
                rows.append(dict(zip(headers, values)))
        return headers, rows

    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise RuntimeError('Reading Excel sources requires: pip install "wanba-business-os[extract]"') from None
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet_name = config.get("sheet")
            if not isinstance(sheet_name, str) or not sheet_name.strip():
                raise ValueError(f"XLSX source {path.name} must explicitly name a worksheet")
            if sheet_name:
                if sheet_name not in workbook.sheetnames:
                    raise ValueError(f"Worksheet not found in {path.name}: {sheet_name}")
                sheet = workbook[sheet_name]
            else:
                sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            try:
                first = next(iterator)
            except StopIteration:
                raise ValueError(f"Worksheet is empty: {path.name}:{sheet.title}") from None
            headers = [str(item).strip() if item is not None else "" for item in first]
            while headers and not headers[-1]:
                headers.pop()
            if not headers or any(not item for item in headers) or len(headers) != len(set(headers)):
                raise ValueError(f"Worksheet has empty or duplicate column names: {path.name}:{sheet.title}")
            rows = []
            for row_number, values in enumerate(iterator, start=2):
                values = list(values[:len(headers)])
                if not values or all(item is None or str(item).strip() == "" for item in values):
                    continue
                values.extend([None] * (len(headers) - len(values)))
                rows.append(dict(zip(headers, values)))
            return headers, rows
        finally:
            workbook.close()

    raise ValueError(f"Unsupported source format: {suffix or '(no extension)'}; use CSV, TSV or XLSX")


DECIMAL_LITERAL_RE = re.compile(
    r"(?:[0-9]+(?:_[0-9]+)*(?:\.[0-9]+(?:_[0-9]+)*)?|\.[0-9]+(?:_[0-9]+)*)(?:[eE][+-]?[0-9]+(?:_[0-9]+)*)?"
)
ALLOWED_FORMULA_OPS = {"+", "-", "*", "/", "(", ")"}


def _load_source(workspace, source_id, config):
    if not isinstance(config, dict):
        raise ValueError(f"Source {source_id!r} must be a mapping")
    if "source_id" in config or "version" in config:
        reg_source_id = config.get("source_id")
        reg_version = config.get("version")
        if not isinstance(reg_source_id, str) or not reg_source_id.strip() or not isinstance(reg_version, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", reg_version):
            raise ValueError(f"Source {source_id!r} must define valid source_id and 64-hex version")
        reg_version = reg_version.lower()
        registry = load_registry(workspace)
        src_record = find_source(registry, reg_source_id)
        if src_record is None:
            raise ValueError(f"Source {source_id!r} references unknown registered source_id: {reg_source_id!r}")
        ver_record = find_version(src_record, reg_version)
        if ver_record is None:
            raise ValueError(f"Source {source_id!r} references unknown version {reg_version[:12]} for {reg_source_id}")
        ver_errors = verify_version(workspace, ver_record)
        if ver_errors:
            raise ValueError("; ".join(ver_errors))
        archived_rel = ver_record["original_path"]
        path = safe_path(workspace, archived_rel)
        if "path" in config and config["path"] is not None:
            if not isinstance(config["path"], str) or Path(config["path"]).is_absolute():
                raise ValueError(f"Source {source_id!r} path must be workspace-relative")
            if safe_path(workspace, Path(config["path"])).resolve() != path.resolve():
                raise ValueError(
                    f"Source {source_id!r} path {config['path']!r} does not match registered version path {archived_rel!r}"
                )
        if config.get("sha256") is not None:
            if not isinstance(config["sha256"], str) or config["sha256"].lower() != reg_version:
                raise ValueError(f"Source {source_id!r} sha256 does not match registered version {reg_version}")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Source file exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB: {archived_rel}")
        headers, rows = _headers_and_rows(path, config)
        return {
            "path": archived_rel,
            "sha256": reg_version,
            "pinned": True,
            "registry_source_id": reg_source_id,
            "registry_version": reg_version,
            "headers": headers,
            "rows": rows,
        }

    if not isinstance(config.get("path"), str):
        raise ValueError(f"Source {source_id!r} must define a workspace-relative path or registered source_id+version")
    raw_path = Path(config["path"])
    if raw_path.is_absolute():
        raise ValueError(f"Source {source_id!r} path must be workspace-relative")
    path = safe_path(workspace, raw_path)
    if not path.is_file():
        raise ValueError(f"Source file does not exist: {config['path']}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Source file exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB: {config['path']}")
    digest = sha256_file(path)
    expected_digest = config.get("sha256")
    if expected_digest is not None:
        if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_digest):
            raise ValueError(f"Source {source_id!r} has an invalid SHA-256 pin")
        if digest.lower() != expected_digest.lower():
            raise ValueError(f"Source hash mismatch for {config['path']}: expected {expected_digest}, got {digest}")
    headers, rows = _headers_and_rows(path, config)
    return {"path": config["path"], "sha256": digest, "pinned": expected_digest is not None, "headers": headers, "rows": rows}


def _aggregate_input(name, config, sources):
    if not isinstance(config, dict):
        raise ValueError(f"Input {name!r} must be a mapping")
    if "value" in config:
        if "source" in config:
            raise ValueError(f"Input {name!r} cannot define both value and source")
        value = _decimal(config["value"], f"Input {name}")
        return value, {"kind": "literal", "value": str(value)}

    source_id = config.get("source")
    if not isinstance(source_id, str) or source_id not in sources:
        raise ValueError(f"Input {name!r} references an unknown source: {source_id!r}")
    source = sources[source_id]
    headers = source["headers"]
    column = config.get("column")
    aggregation = config.get("aggregation")
    filters = config.get("filters", {})
    if not isinstance(aggregation, str) or aggregation not in AGGREGATIONS:
        raise ValueError(f"Input {name!r} must explicitly define a supported aggregation: {sorted(AGGREGATIONS)}")
    if not isinstance(filters, dict):
        raise ValueError(f"Filters for input {name!r} must be a mapping")
    if aggregation not in {"count"} and (not isinstance(column, str) or column not in headers):
        raise ValueError(f"Input {name!r} requires a valid source column")
    unknown_filters = sorted(set(filters) - set(headers))
    if unknown_filters:
        raise ValueError(f"Unknown filter columns for input {name!r}: {unknown_filters}")

    allowed = {
        key: {_filter_text(item) for item in value} if isinstance(value, list) else {_filter_text(value)}
        for key, value in filters.items()
    }
    selected = [
        row for row in source["rows"]
        if all(_filter_text(row.get(key)) in values for key, values in allowed.items())
    ]
    if not selected:
        raise ValueError(f"Input {name!r} matched no rows in source {source_id!r}; filters={filters!r}")

    expected_rows = config.get("expected_rows")
    if expected_rows is not None:
        if isinstance(expected_rows, bool) or not isinstance(expected_rows, int) or expected_rows < 0:
            raise ValueError(f"expected_rows for input {name!r} must be a non-negative integer")
        if len(selected) != expected_rows:
            raise ValueError(f"Input {name!r} matched {len(selected)} rows; expected_rows={expected_rows}")

    with localcontext() as ctx:
        ctx.prec = 38
        if aggregation == "count":
            result = Decimal(len(selected))
        elif aggregation == "count_distinct":
            distinct = {_filter_text(row.get(column)) for row in selected if _filter_text(row.get(column))}
            result = Decimal(len(distinct))
        elif aggregation == "first":
            if len(selected) != 1:
                raise ValueError(f"Input {name!r} uses first but matched {len(selected)} rows; add filters or use an aggregation")
            result = _decimal(selected[0].get(column), f"Input {name} column {column}")
        else:
            values = [_decimal(row.get(column), f"Input {name} column {column}") for row in selected]
            if aggregation == "sum":
                result = sum(values, Decimal(0))
            elif aggregation == "avg":
                result = sum(values, Decimal(0)) / Decimal(len(values))
            elif aggregation == "min":
                result = min(values)
            else:
                result = max(values)

    lineage = {
        "kind": "source", "source": source_id, "path": source["path"],
        "sha256": source["sha256"], "column": column, "aggregation": aggregation,
        "filters": filters, "matched_rows": len(selected), "value": str(result),
    }
    if source.get("registry_source_id"):
        lineage["registry_source_id"] = source["registry_source_id"]
        lineage["registry_version"] = source["registry_version"]
    return result, lineage


def parse_formula_ast(formula):
    if not isinstance(formula, str) or not formula.strip() or len(formula) > 512:
        raise ValueError("Each check must define a formula of at most 512 characters")
    literals = {}
    rewritten = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(formula).readline))
    except tokenize.TokenError as exc:
        raise ValueError(f"Invalid formula: {exc}") from None
    for tok in tokens:
        if tok.type in {tokenize.ENCODING, tokenize.NEWLINE, tokenize.NL, tokenize.ENDMARKER}:
            continue
        if tok.type == tokenize.NUMBER:
            if not DECIMAL_LITERAL_RE.fullmatch(tok.string):
                raise ValueError(f"Formula contains unsupported numeric literal: {tok.string!r}")
            placeholder = f"__lit_{len(literals)}"
            literals[placeholder] = Decimal(tok.string.replace("_", ""))
            rewritten.append(placeholder)
        elif tok.type == tokenize.NAME:
            if tok.string.startswith("__lit_"):
                raise ValueError(f"Reserved identifier in formula: {tok.string}")
            rewritten.append(tok.string)
        elif tok.type == tokenize.OP and tok.string in ALLOWED_FORMULA_OPS:
            rewritten.append(tok.string)
        else:
            raise ValueError("Formula supports only numeric literals, input names, parentheses and + - * / operators")
    if not rewritten:
        raise ValueError("Each check must define a non-empty formula")
    try:
        tree = ast.parse(" ".join(rewritten), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid formula: {exc.msg}") from None
    nodes = list(ast.walk(tree))
    if len(nodes) > 100:
        raise ValueError("Formula is too complex")
    for node in nodes:
        if not isinstance(
            node,
            (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Name, ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.UAdd, ast.USub),
        ):
            raise ValueError("Formula supports only numeric literals, input names, parentheses and + - * / operators")
    return tree, literals


def _eval_node(node, values, literals):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, values, literals)
    if isinstance(node, ast.Name):
        if node.id in literals:
            return literals[node.id]
        if node.id not in values:
            raise ValueError(f"Formula references an undefined input: {node.id}")
        return values[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand, values, literals)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        left = _eval_node(node.left, values, literals)
        right = _eval_node(node.right, values, literals)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if right == 0:
            raise ValueError("Formula division by zero")
        return left / right
    raise ValueError("Formula supports only numeric literals, input names, parentheses and + - * / operators")


def _evaluate_formula(formula, values):
    tree, literals = parse_formula_ast(formula)
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id not in literals}
    missing = sorted(used - set(values))
    unused = sorted(set(values) - used)
    if missing:
        raise ValueError(f"Formula references undefined inputs: {missing}")
    if unused:
        raise ValueError(f"Formula has unused inputs: {unused}")
    try:
        with localcontext() as ctx:
            ctx.prec = 38
            result = _eval_node(tree, values, literals)
    except (InvalidOperation, ZeroDivisionError) as exc:
        raise ValueError(f"Formula calculation failed: {exc}") from None
    if not result.is_finite():
        raise ValueError("Formula result must be finite")
    return result


_MARKDOWN_FRONTMATTER = re.compile(
    r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.MULTILINE | re.DOTALL
)
_MARKDOWN_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def _markdown_blocks(text):
    frontmatter = _MARKDOWN_FRONTMATTER.match(text)
    if frontmatter:
        try:
            metadata = yaml.safe_load(frontmatter.group(1))
        except yaml.YAMLError:
            metadata = None
        if isinstance(metadata, dict):
            text = text[frontmatter.end():]

    blocks = []
    fence = None
    in_comment = False
    for line in text.splitlines():
        marker = _MARKDOWN_FENCE.match(line)
        if fence is not None:
            if (
                marker and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence) and not marker[2].strip()
            ):
                fence = None
            continue
        if not in_comment and marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            continue

        visible = []
        while line:
            if in_comment:
                _, end, line = line.partition("-->")
                in_comment = not end
            else:
                before, start, line = line.partition("<!--")
                visible.append(before)
                in_comment = bool(start)
        visible_line = "".join(visible)
        if visible_line.strip():
            blocks.append(visible_line)
    return blocks


def _docx_table_blocks(table):
    blocks = []
    for row in table.rows:
        unique_cells = []
        seen_tcs = []
        for cell in row.cells:
            tc = getattr(cell, "_tc", None)
            if tc is not None and any(tc is existing for existing in seen_tcs):
                continue
            if tc is not None:
                seen_tcs.append(tc)
            unique_cells.append(cell)
        value = " | ".join(cell.text.replace("\n", " ") for cell in unique_cells)
        if value.strip(" |"):
            blocks.append(value)
        for cell in unique_cells:
            for nested in getattr(cell, "tables", ()):
                blocks.extend(_docx_table_blocks(nested))
    return blocks


def _docx_blocks(path):
    try:
        from docx import Document
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        raise RuntimeError('Reading DOCX reports requires: pip install "wanba-business-os[extract]"') from None
    document = Document(path)
    blocks = []
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            value = Paragraph(child, document).text
            if value.strip():
                blocks.append(value)
        elif isinstance(child, CT_Tbl):
            blocks.extend(_docx_table_blocks(Table(child, document)))
    return blocks


def _pptx_shape_blocks(shape):
    blocks = []
    if getattr(shape, "has_text_frame", False):
        value = "\n".join(paragraph.text for paragraph in shape.text_frame.paragraphs)
        if value.strip():
            blocks.append(value)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            value = " | ".join(cell.text.replace("\n", " ") for cell in row.cells)
            if value.strip():
                blocks.append(value)
    if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):
        for child in shape.shapes:
            blocks.extend(_pptx_shape_blocks(child))
    return blocks


def _report_blocks(path, config):
    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt", ".csv", ".tsv"}:
        text = path.read_text(encoding="utf-8-sig")
        return _markdown_blocks(text) if suffix in {".md", ".markdown"} else [line for line in text.splitlines() if line.strip()]
    if suffix == ".docx":
        return _docx_blocks(path)
    if suffix == ".pptx":
        try:
            from pptx import Presentation
        except ImportError:
            raise RuntimeError('Reading PPTX reports requires: pip install "wanba-business-os[extract]"') from None
        presentation = Presentation(path)
        return [
            block for slide in presentation.slides
            for shape in slide.shapes for block in _pptx_shape_blocks(shape)
        ]
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError('Reading PDF reports requires: pip install "wanba-business-os[extract]"') from None
        reader = PdfReader(path)
        return [page.extract_text() or "" for page in reader.pages]
    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise RuntimeError('Reading XLSX reports requires: pip install "wanba-business-os[extract]"') from None
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet_name = config.get("sheet") if isinstance(config, dict) else None
            sheets = [workbook[sheet_name]] if sheet_name else workbook.worksheets
            blocks = []
            for sheet in sheets:
                for row in sheet.iter_rows(values_only=True):
                    values = [_filter_text(item) for item in row if item is not None]
                    if values:
                        blocks.append(" | ".join(values))
            return blocks
        finally:
            workbook.close()
    raise ValueError(f"Unsupported report format: {suffix or '(no extension)'}; use Markdown, TXT, DOCX, PPTX, PDF or XLSX")


def _find_report_value(blocks, target):
    if not isinstance(target, dict) or not isinstance(target.get("anchor"), str) or not target["anchor"].strip():
        raise ValueError("Each check target must define a non-empty literal anchor")
    anchor = target["anchor"]
    occurrences = []
    for block_index, block in enumerate(blocks):
        offset = 0
        while True:
            position = block.find(anchor, offset)
            if position < 0:
                break
            tail = block[position + len(anchor):]
            tokens = list(NUMBER_PATTERN.finditer(tail))
            occurrences.append({
                "tokens": tokens, "tail": tail,
                "block_index": block_index, "context": block[:500],
            })
            offset = position + len(anchor)
    if not occurrences:
        raise ValueError(f"Report anchor was not found: {anchor}")
    occurrence = target.get("occurrence")
    if occurrence is None:
        if len(occurrences) != 1:
            raise ValueError(f"Report anchor matched {len(occurrences)} times; set occurrence explicitly")
        selected = occurrences[0]
    else:
        if isinstance(occurrence, bool) or not isinstance(occurrence, int) or occurrence < 1:
            raise ValueError("Target occurrence must be a positive 1-based integer")
        if occurrence > len(occurrences):
            raise ValueError(f"Report anchor occurrence {occurrence} requested, but only {len(occurrences)} matches exist")
        selected = occurrences[occurrence - 1]
    number_index = target.get("number_index")
    if number_index is None:
        if len(selected["tokens"]) != 1:
            raise ValueError(f"Report anchor has {len(selected['tokens'])} numbers after it; set number_index explicitly")
        number_index = 0
    if isinstance(number_index, bool) or not isinstance(number_index, int) or number_index < 0:
        raise ValueError("Target number_index must be a non-negative zero-based integer")
    if number_index >= len(selected["tokens"]):
        raise ValueError(f"Target number_index {number_index} requested, but only {len(selected['tokens'])} numbers follow the anchor")
    token = selected["tokens"][number_index]
    return {
        "value": token.group(0), "suffix": selected["tail"][token.end():].lstrip(),
        "block_index": selected["block_index"], "context": selected["context"],
    }


def _validate_check(check, blocks, sources, *, metrics_map=None, require_metrics=False, disabled_plugins=()):
    if not isinstance(check, dict):
        raise ValueError("Check definition must be a mapping")
    check_id = check.get("id")
    if not isinstance(check_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", check_id):
        raise ValueError("Each check must have a unique id using letters, numbers, dot, underscore or hyphen")
    if require_metrics and not check.get("metric_id"):
        raise ValueError(f"Check {check_id!r} must bind an authoritative metric_id when require_metrics is true")
    if check.get("metric_id") is not None:
        check = enforce_metric_contract(check, metrics_map or {}, disabled_plugin_ids=disabled_plugins)
    inputs = check.get("inputs")
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError(f"Check {check_id!r} must define a non-empty inputs mapping")
    values = {}
    input_details = {}
    for name, config in inputs.items():
        if not isinstance(name, str) or not name.isidentifier() or name.startswith("__lit_"):
            raise ValueError(f"Invalid input name in check {check_id!r}: {name!r}")
        values[name], input_details[name] = _aggregate_input(name, config, sources)
    expected = _evaluate_formula(check.get("formula"), values)

    decimals = check.get("decimals", 2)
    if isinstance(decimals, bool) or not isinstance(decimals, int) or not 0 <= decimals <= 12:
        raise ValueError(f"decimals for check {check_id!r} must be an integer from 0 to 12")
    quantum = Decimal(1).scaleb(-decimals)
    rounded_expected = expected.quantize(quantum, rounding=ROUND_HALF_UP)
    tolerance = _decimal(check.get("tolerance", "0"), f"Tolerance for check {check_id}")
    if tolerance < 0:
        raise ValueError(f"Tolerance for check {check_id!r} cannot be negative")

    found = _find_report_value(blocks, check.get("target"))
    actual = _decimal(found["value"], f"Report value for check {check_id}")
    expected_unit = check.get("unit")
    if expected_unit is None:
        raise ValueError(f"Check {check_id!r} must define an explicit non-empty unit")
    if expected_unit is not None:
        if not isinstance(expected_unit, str) or not expected_unit.strip():
            raise ValueError(f"unit for check {check_id!r} must be a non-empty string")
        unit = expected_unit.strip()
        if not found["suffix"].startswith(unit):
            raise ValueError(f"Report unit mismatch for check {check_id}: expected {unit!r}, got {found['suffix'][:40]!r}")
        if len(found["suffix"]) > len(unit) and found["suffix"][len(unit)] not in " \t\r\n，,。；;、:：)]）":
            raise ValueError(f"Report unit mismatch for check {check_id}: expected {unit!r}, got {found['suffix'][:40]!r}")

    difference = actual - rounded_expected
    passed = abs(difference) <= tolerance
    return {
        "id": check_id, "metric_id": check.get("metric_id"), "status": "passed" if passed else "failed",
        "formula": check["formula"], "inputs": input_details,
        "expected_raw": str(expected), "expected_rounded": str(rounded_expected),
        "actual": str(actual), "difference": str(difference), "tolerance": str(tolerance),
        "decimals": decimals, "unit": expected_unit, "report_context": found["context"],
        "report_block_index": found["block_index"],
        "message": None if passed else f"Value mismatch: expected {rounded_expected}, report contains {actual}",
    }


def validate_report_manifest(
    workspace,
    manifest_path,
    *,
    require_pinned_sources=False,
    expected_report_path=None,
    metrics_snapshot=None,
    require_metrics=False,
    required_metric_ids=(),
):
    workspace = Path(workspace).resolve()
    result = {
        "ok": False, "manifest": str(manifest_path), "manifest_sha256": None, "report": None,
        "sources": {}, "checks": [], "errors": [], "warnings": [], "summary": {},
    }
    try:
        manifest_file = safe_path(workspace, manifest_path)
        if not manifest_file.is_file():
            raise ValueError(f"Report numeric manifest does not exist: {manifest_path}")
        if manifest_file.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("Report numeric manifest exceeds 2 MB")
        result["manifest"] = manifest_file.relative_to(workspace).as_posix()
        result["manifest_sha256"] = sha256_file(manifest_file)
        manifest = yaml.safe_load(manifest_file.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise ValueError("Report numeric manifest must be a mapping with schema_version: 1")

        report_config = manifest.get("report")
        if isinstance(report_config, str):
            report_config = {"path": report_config}
        if not isinstance(report_config, dict) or not isinstance(report_config.get("path"), str):
            raise ValueError("Manifest report must define a workspace-relative path")
        report_raw = Path(report_config["path"])
        if report_raw.is_absolute():
            raise ValueError("Report path must be workspace-relative")
        report_file = safe_path(workspace, report_raw)
        if expected_report_path is not None:
            expected_file = safe_path(workspace, Path(expected_report_path))
            if report_file.resolve() != expected_file.resolve():
                raise ValueError(
                    f"Manifest report path {report_config['path']!r} does not match expected deliverable "
                    f"{expected_file.relative_to(workspace).as_posix()!r}"
                )
        if not report_file.is_file():
            raise ValueError(f"Report file does not exist: {report_config['path']}")
        if report_file.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Report file exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB")
        result["report"] = {"path": report_file.relative_to(workspace).as_posix(), "sha256": sha256_file(report_file)}
        blocks = _report_blocks(report_file, report_config)

        source_configs = manifest.get("sources", {})
        if not isinstance(source_configs, dict):
            raise ValueError("Manifest sources must be a mapping keyed by source id")
        sources = {}
        for source_id, config in source_configs.items():
            if not isinstance(source_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", source_id):
                result["errors"].append(f"Invalid source id: {source_id!r}")
                continue
            try:
                loaded = _load_source(workspace, source_id, config)
                sources[source_id] = loaded
                source_entry = {
                    "path": loaded["path"],
                    "sha256": loaded["sha256"],
                    "pinned": bool(loaded.get("pinned")),
                }
                if loaded.get("registry_source_id"):
                    source_entry["registry_source_id"] = loaded["registry_source_id"]
                    source_entry["registry_version"] = loaded["registry_version"]
                result["sources"][source_id] = source_entry
                if not loaded.get("pinned"):
                    if require_pinned_sources:
                        result["errors"].append(
                            f"Source {source_id!r} must be version-pinned (sha256 or source_id+version) for delivery verification"
                        )
                    else:
                        result["warnings"].append(
                            f"Source {source_id!r} is not SHA-256 pinned; record sha256 to lock this data version"
                        )
            except Exception as exc:
                result["errors"].append(f"Source {source_id!r}: {exc}")

        manifest_requires_metrics = manifest.get("require_metrics", False)
        if not isinstance(manifest_requires_metrics, bool):
            raise ValueError("Manifest require_metrics must be boolean")
        require_metrics = require_metrics or manifest_requires_metrics

        checks = manifest.get("checks")
        if not isinstance(checks, list) or not checks:
            raise ValueError("Manifest checks must be a non-empty list")

        if metrics_snapshot is None:
            from .plugins import disabled_plugin_ids

            metrics_catalog = load_metrics_catalog(workspace)
            disabled_plugins = disabled_plugin_ids(workspace)
        else:
            metrics_catalog = metrics_snapshot
            disabled_plugins = metrics_snapshot.get("disabled_plugins", ())
        uses_metrics = require_metrics or any(isinstance(c, dict) and c.get("metric_id") is not None for c in checks)
        if uses_metrics and metrics_catalog["errors"]:
            for err in metrics_catalog["errors"]:
                result["errors"].append(f"Metrics catalog: {err}")

        seen_ids = set()
        for check in checks:
            check_id = check.get("id") if isinstance(check, dict) else None
            if isinstance(check_id, str) and check_id in seen_ids:
                result["errors"].append(f"Duplicate check id: {check_id}")
                continue
            if isinstance(check_id, str):
                seen_ids.add(check_id)
            try:
                item = _validate_check(
                    check,
                    blocks,
                    sources,
                    metrics_map=metrics_catalog["metrics"],
                    require_metrics=require_metrics,
                    disabled_plugins=disabled_plugins,
                )
                result["checks"].append(item)
                if item["status"] != "passed":
                    result["errors"].append(f"Check {item['id']}: {item['message']}")
            except Exception as exc:
                result["checks"].append({"id": check_id, "status": "error", "message": str(exc)})
                result["errors"].append(f"Check {check_id or '(unknown)'}: {exc}")
        verified_metric_ids = {item["metric_id"] for item in result["checks"] if item["status"] == "passed"}
        missing_metrics = sorted(set(required_metric_ids).difference(verified_metric_ids))
        if missing_metrics:
            result["errors"].append("Required metric IDs not verified: " + ", ".join(missing_metrics))
    except Exception as exc:
        result["errors"].append(str(exc))

    passed = sum(item.get("status") == "passed" for item in result["checks"])
    failed = sum(item.get("status") == "failed" for item in result["checks"])
    errored = sum(item.get("status") == "error" for item in result["checks"])
    result["summary"] = {"total": len(result["checks"]), "passed": passed, "failed": failed, "errors": errored}
    result["ok"] = not result["errors"]
    return result
