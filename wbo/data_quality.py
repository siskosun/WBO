"""Deterministic checks over version-pinned, explicitly selected tabular data."""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .query_receipt import create_query_receipt
from .tabular import filter_text, load_source
from .util import safe_path, sha256_file
from .validation_common import (error, fields, ident, read_manifest, result_base, text)

RULE_FIELDS = {
    "required_columns": (("columns",), ()),
    "column_type": (("column", "expected_type"), ()),
    "not_null": (("column",), ()),
    "unique_by": (("columns",), ()),
    "allowed_values": (("column", "values"), ()),
    "range": (("column",), ("min", "max")),
    "row_count": ((), ("min", "max")),
    "required_partitions": (("columns", "values"), ()),
    "max_date": (("column", "min_date"), ()),
}
TYPES = {"string", "integer", "decimal", "date", "datetime", "boolean"}
SAMPLE_LIMIT = 20


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value):
    if _blank(value) or isinstance(value, bool):
        raise ValueError("Expected a finite decimal")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError("Expected a finite decimal") from None
    if not number.is_finite():
        raise ValueError("Expected a finite decimal")
    return number


def _date(value):
    if isinstance(value, datetime):
        if value.time() != time():
            raise ValueError("Expected a date without time")
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("Expected YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return parsed


def _type_matches(value, kind):
    if _blank(value):
        return False
    try:
        if kind == "string":
            return isinstance(value, str)
        if kind == "decimal":
            _number(value)
        elif kind == "integer":
            number = _number(value)
            return number == number.to_integral_value()
        elif kind == "date":
            _date(value)
        elif kind == "datetime":
            if not isinstance(value, datetime):
                if not isinstance(value, str) or "T" not in value:
                    return False
                datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif kind == "boolean":
            return isinstance(value, (bool, str, int)) and str(value).lower() in {"true", "false", "0", "1"}
        return True
    except (ValueError, TypeError, OverflowError):
        return False


def _columns(value):
    if not isinstance(value, list) or not value:
        raise ValueError("columns must be a non-empty list")
    result = [text(column, "column") for column in value]
    if len(set(result)) != len(result):
        raise ValueError("columns must be unique")
    return result


def _nonnegative(value):
    if type(value) is not int or value < 0:
        raise ValueError("Row count limits must be non-negative integers")
    return value


def _limits(check, converter):
    if not ({"min", "max"} & set(check)):
        raise ValueError("At least one of min/max is required")
    low = converter(check["min"]) if "min" in check else None
    high = converter(check["max"]) if "max" in check else None
    if low is not None and high is not None and low > high:
        raise ValueError("min must not exceed max")
    return low, high


def _scalar(value):
    if isinstance(value, (dict, list, tuple, set)) or _blank(value):
        raise ValueError("Expected a non-empty scalar")
    if not isinstance(value, (str, int, float, bool, date, Decimal)):
        raise ValueError("Unsupported scalar")
    if isinstance(value, (float, Decimal)) and not Decimal(str(value)).is_finite():
        raise ValueError("Expected a finite scalar")
    return filter_text(value)


def _row_failures(rows, predicate):
    count, samples = 0, []
    for index, row in enumerate(rows, start=1):
        if predicate(row):
            count += 1
            if len(samples) < SAMPLE_LIMIT:
                samples.append(index)
    return count, samples


def _evaluate(check, headers, rows):
    kind = check["type"]
    required, optional = RULE_FIELDS[kind]
    fields(check, required=("id", "type", "source", *required), optional=optional, label="quality check")
    cols = _columns(check["columns"]) if "columns" in check else (
        [text(check["column"], "column")] if "column" in check else [])
    missing = [column for column in cols if column not in headers]
    if kind == "required_columns":
        return not missing, {"missing_columns": missing}
    if missing:
        return False, {"missing_columns": missing}
    column = cols[0] if cols else None

    if kind == "row_count":
        low, high = _limits(check, _nonnegative)
        count = len(rows)
        return ((low is None or count >= low) and (high is None or count <= high)), {
            "row_count": count, "min": low, "max": high}
    if kind == "column_type":
        expected = check["expected_type"]
        if not isinstance(expected, str) or expected not in TYPES:
            raise ValueError("Unsupported expected_type")
        bad = lambda row: not _type_matches(row[column], expected)
    elif kind == "not_null":
        bad = lambda row: _blank(row[column])
    elif kind == "unique_by":
        seen = set()

        def bad(row):
            key = tuple(filter_text(row[name]) for name in cols)
            repeated = key in seen or any(not part for part in key)
            seen.add(key)
            return repeated
    elif kind == "allowed_values":
        values = check["values"]
        if not isinstance(values, list) or not values:
            raise ValueError("values must be a non-empty list")
        allowed = {_scalar(value) for value in values}
        bad = lambda row: _blank(row[column]) or filter_text(row[column]) not in allowed
    elif kind == "range":
        low, high = _limits(check, _number)

        def bad(row):
            try:
                value = _number(row[column])
                return (low is not None and value < low) or (high is not None and value > high)
            except ValueError:
                return True
    elif kind == "required_partitions":
        values = check["values"]
        if not isinstance(values, list) or not values or any(
            not isinstance(value, list) or len(value) != len(cols) for value in values
        ):
            raise ValueError("values must be a non-empty list of dimension tuples matching columns")
        expected = {tuple(_scalar(part) for part in value) for value in values}
        if len(expected) != len(values):
            raise ValueError("Expected dimension tuples must be unique")
        observed = {tuple(filter_text(row[name]) for name in cols) for row in rows}
        absent = sorted(expected - observed)
        return not absent, {"missing_count": len(absent), "missing_partitions": absent[:SAMPLE_LIMIT]}
    elif kind == "max_date":
        minimum = _date(check["min_date"])
        latest, invalid, samples = None, 0, []
        for index, row in enumerate(rows, start=1):
            try:
                value = _date(row[column])
                latest = value if latest is None else max(latest, value)
            except (ValueError, TypeError):
                invalid += 1
                if len(samples) < SAMPLE_LIMIT:
                    samples.append(index)
        return (invalid == 0 and latest is not None and latest >= minimum), {
            "max_date": latest.isoformat() if latest else None, "min_date": minimum.isoformat(),
            "invalid_count": invalid, "sample_data_row_indices": samples}
    else:
        raise ValueError(f"Unsupported rule: {kind}")
    count, samples = _row_failures(rows, bad)
    # An empty result must never pass a row-level check vacuously.
    return count == 0 and bool(rows), {"invalid_count": count, "row_count": len(rows),
                                      "sample_data_row_indices": samples}


def validate_data_quality(workspace, manifest_path, *, require_query_receipts=False):
    workspace = Path(workspace).absolute()
    result = result_base(manifest_path)
    result.update(sources={}, checks=[], query_receipts={})
    try:
        data, relative, manifest_sha = read_manifest(workspace, manifest_path)
        result.update(manifest=relative, manifest_sha256=manifest_sha)
        fields(data, required=("schema_version", "sources", "checks"), label="data quality manifest")
        if not isinstance(data["sources"], dict) or not data["sources"]:
            raise ValueError("Quality sources must be a non-empty mapping")
        if not isinstance(data["checks"], list) or not data["checks"]:
            raise ValueError("Quality checks must be a non-empty list")
        loaded = {}
        for alias, config in data["sources"].items():
            ident(alias, "source alias")
            fields(config, required=("source_id", "version"),
                   optional=("sheet", "encoding", "delimiter", "query_receipt"), label=f"source {alias}")
            table = load_source(workspace, alias, config)
            if not table.get("registry_source_id"):
                raise ValueError("Quality source must use source_id and version")
            loaded[alias] = table
            result["sources"][alias] = {key: table[key] for key in
                ("path", "sha256", "registry_source_id", "registry_version", "table_view")}
            result["sources"][alias]["evidence_level"] = "wbo_integrity_verified"
            receipt_path = config.get("query_receipt")
            if require_query_receipts and receipt_path is None:
                raise ValueError(f"Source {alias} requires a query receipt")
            if receipt_path is not None:
                text(receipt_path, "query_receipt")
                if Path(receipt_path).is_absolute():
                    raise ValueError("query_receipt must be workspace-relative")
                receipt = create_query_receipt(workspace, receipt_path, require_pin=True)
                if not receipt["ok"]:
                    raise ValueError(f"Query receipt failed for {alias}: {receipt['errors']}")
                if (receipt["result"]["source_id"], receipt["result"]["version"]) != (
                    table["registry_source_id"], table["registry_version"]
                ):
                    raise ValueError(f"Query receipt result does not match quality source {alias}")
                result["query_receipts"][alias] = receipt
        seen, checked_sources = set(), set()
        for check in data["checks"]:
            if not isinstance(check, dict):
                raise ValueError("Each quality check must be a mapping")
            cid = ident(check.get("id"), "check id")
            kind = text(check.get("type"), "check type")
            alias = text(check.get("source"), "check source")
            if cid in seen or alias not in loaded or kind not in RULE_FIELDS:
                raise ValueError(f"Duplicate check ID or unknown source/rule: {cid}")
            seen.add(cid)
            checked_sources.add(alias)
            table = loaded[alias]
            passed, actual = _evaluate(check, table["headers"], table["rows"])
            result["checks"].append({"id": cid, "type": kind, "source": alias,
                                     "status": "passed" if passed else "failed", "actual": actual})
            if not passed:
                result["errors"].append({"code": "QUALITY_CHECK_FAILED", "message": f"Check {cid} failed",
                                         "check_id": cid})
        if checked_sources != set(loaded):
            raise ValueError("Every declared quality source must have at least one check")
        for source in result["sources"].values():
            if sha256_file(safe_path(workspace, source["path"])) != source["sha256"]:
                raise ValueError("Source changed during validation")
        result["ok"] = not result["errors"]
        result["status"] = "passed" if result["ok"] else "failed"
        return result
    except Exception as exc:
        return error(result, "INVALID_DATA_QUALITY_MANIFEST", exc)
