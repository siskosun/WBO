"""Validate workflow action artifacts and declared JSON outputs."""

import csv
import hashlib
import json
import math
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from .source_registry import load_registry, verify_reference
from .tabular import read_delimited_table
from .util import safe_path, sha256_file


RULES_BY_FORMAT = {
    "csv": {"required_columns", "min_rows", "unique_by", "column_equals"},
    "json": {"required_fields", "field_equals", "source_refs", "artifact_refs", "output_ref"},
}
JSON_FIELD_TYPES = {
    "string": str,
    "integer": int,
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}
SCALAR_INPUT_TYPES = {"text", "number", "boolean"}


def _names(value):
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(name, str) and name.strip() for name in value)
        and len(value) == len(set(value))
    )


def _scalar_reference(spec, input_types, *, text_only=False):
    if not isinstance(spec, dict):
        return False
    if set(spec) == {"input"}:
        name = spec["input"]
        kinds = {"text"} if text_only else SCALAR_INPUT_TYPES
        return isinstance(name, str) and input_types.get(name) in kinds
    if set(spec) != {"literal"}:
        return False
    value = spec["literal"]
    if text_only:
        return isinstance(value, str)
    if type(value) is float:
        return math.isfinite(value)
    return value is None or type(value) in (str, int, bool)


def valid_json_fields(fields):
    return (
        isinstance(fields, dict)
        and bool(fields)
        and all(
            isinstance(name, str)
            and name.strip()
            and isinstance(kind, str)
            and kind in JSON_FIELD_TYPES.keys() | {"number"}
            for name, kind in fields.items()
        )
    )


def _valid_output_ref(ref, earlier_outputs):
    return (
        isinstance(ref, dict)
        and set(ref) == {"step", "path_field", "sha256_field"}
        and isinstance(ref["step"], str)
        and ref["step"] in earlier_outputs
        and _names([ref["path_field"], ref["sha256_field"]])
    )


def artifact_spec_errors(spec, input_types, earlier_outputs):
    if not isinstance(spec, dict) or set(spec) - {"format", "checks"}:
        return ["must contain only format and optional checks"]
    fmt = spec.get("format")
    if not isinstance(fmt, str) or fmt not in RULES_BY_FORMAT:
        return ["format must be csv or json"]
    checks = spec.get("checks", {})
    if not isinstance(checks, dict):
        return ["checks must be a mapping"]

    errors = []
    for rule, value in checks.items():
        if rule not in RULES_BY_FORMAT[fmt]:
            errors.append(f"unknown {fmt} check: {rule}")
        elif rule == "min_rows" and (type(value) is not int or value < 0):
            errors.append("min_rows must be a non-negative integer")
        elif rule in {"required_columns", "unique_by"} and not _names(value):
            errors.append(f"{rule} must be a non-empty list of distinct column names")
        elif rule in {"column_equals", "field_equals"} and (
            not isinstance(value, dict)
            or not value
            or any(
                not isinstance(name, str)
                or not name.strip()
                or not _scalar_reference(ref, input_types, text_only=rule == "column_equals")
                for name, ref in value.items()
            )
        ):
            errors.append(f"{rule} must map names to compatible input or literal references")
        elif rule == "required_fields" and not valid_json_fields(value):
            errors.append("required_fields must map JSON field names to supported types")
        elif rule in {"source_refs", "artifact_refs"} and (not isinstance(value, str) or not value.strip()):
            errors.append(f"{rule} must name a JSON array field")
        elif rule == "output_ref" and not _valid_output_ref(value, earlier_outputs):
            errors.append("output_ref must specify an earlier required output step and distinct path_field and sha256_field names")
    return errors


def action_input_names(step):
    """Find workflow inputs used by arguments or comparison rules."""
    refs = list(step.get("args", {}).values())
    for artifact in step["artifacts"].values():
        checks = artifact.get("checks", {})
        refs.extend(checks.get("column_equals", {}).values())
        refs.extend(checks.get("field_equals", {}).values())
    return {ref["input"] for ref in refs if "input" in ref}


def issue(code, message, **details):
    return {"code": code, "message": message, **details}


def _expected(ref, inputs):
    return inputs[ref["input"]] if "input" in ref else ref["literal"]


def _csv_issues(path, checks, inputs):
    headers, rows = read_delimited_table(path, strict=True)
    key_fields = checks.get("unique_by", [])
    comparisons = checks.get("column_equals", {})
    required = dict.fromkeys([*checks.get("required_columns", []), *key_fields, *comparisons])
    errors = [
        issue("MISSING_COLUMN", f"CSV requires column {name!r}.", field=name)
        for name in required
        if name not in headers
    ]
    minimum = checks.get("min_rows", 0)
    if len(rows) < minimum:
        errors.append(issue("MIN_ROWS", f"CSV requires at least {minimum} data rows."))
    if any(error["code"] == "MISSING_COLUMN" for error in errors):
        return errors

    if key_fields:
        seen = set()
        for row_index, row in enumerate(rows, start=1):
            key = tuple(row[name] for name in key_fields)
            if any(not value.strip() for value in key):
                errors.append(issue("EMPTY_KEY", "CSV key contains an empty value.", row=row_index, fields=key_fields))
                break
            if key in seen:
                errors.append(issue("DUPLICATE_KEY", "CSV key is repeated.", row=row_index, fields=key_fields))
                break
            seen.add(key)
    for name, ref in comparisons.items():
        expected = _expected(ref, inputs)
        for row_index, row in enumerate(rows, start=1):
            if row[name] != expected:
                errors.append(issue("VALUE_MISMATCH", f"CSV column {name!r} differs from the declared value.", row=row_index, field=name))
                break
    return errors


def _reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _unique_json_keys(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate JSON field")
        result[name] = value
    return result


def _field_matches(value, kind):
    if kind == "number":
        return type(value) is int or (type(value) is float and math.isfinite(value))
    return type(value) is JSON_FIELD_TYPES[kind]


def _source_ref_issue(workspace, value, field):
    if not isinstance(value, list) or not value:
        return issue("INVALID_SOURCE_REF", f"JSON field {field!r} must be a non-empty array of source references.", field=field)
    registry = load_registry(workspace)
    for entry in value:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(key), str) or not entry[key] for key in ("id", "version", "resource")):
            return issue("INVALID_SOURCE_REF", f"JSON field {field!r} requires id, version and resource.", field=field)
        _, errors = verify_reference(registry, entry)
        if errors:
            return issue("INVALID_SOURCE_REF", f"JSON field {field!r}: {errors[0]}", field=field)
    return None


def _artifact_ref_issue(value, field, dependencies):
    if not isinstance(value, list) or not value:
        return issue("INVALID_ARTIFACT_REF", f"JSON field {field!r} must be a non-empty array of artifact references.", field=field)
    declared = {artifact["artifact_id"]: artifact["sha256"] for artifact in dependencies.values()}
    for entry in value:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"artifact_id", "sha256"}
            or not isinstance(entry["artifact_id"], str)
            or not isinstance(entry["sha256"], str)
            or declared.get(entry["artifact_id"]) != entry["sha256"]
        ):
            return issue("INVALID_ARTIFACT_REF", f"JSON field {field!r} requires a declared input artifact and its accepted SHA-256.", field=field)
    return None


def _parse_json(text):
    return json.loads(text, parse_constant=_reject_json_constant, object_pairs_hook=_unique_json_keys)


def _required_field_issues(obj, fields):
    return [
        issue("INVALID_FIELD", f"JSON field {name!r} must be present with type {kind}.", field=name)
        for name, kind in fields.items()
        if name not in obj or not _field_matches(obj[name], kind)
    ]


def json_output_sha256(path, fields):
    payload = path.read_bytes()
    try:
        obj = _parse_json(payload.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Invalid JSON output {path.name!r}: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Invalid JSON output {path.name!r}: root must be an object.")
    errors = _required_field_issues(obj, fields)
    if errors:
        raise ValueError(f"Invalid JSON output {path.name!r}: " + " ".join(error["message"] for error in errors))
    return hashlib.sha256(payload).hexdigest()


def _json_issues(workspace, path, checks, inputs, dependencies, output_receipts):
    obj = _parse_json(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        return [issue("INVALID_FIELD", "JSON artifact must be an object.")]
    errors = _required_field_issues(obj, checks.get("required_fields", {}))
    for name, ref in checks.get("field_equals", {}).items():
        expected = _expected(ref, inputs)
        if name not in obj or type(obj[name]) is not type(expected) or obj[name] != expected:
            errors.append(issue("VALUE_MISMATCH", f"JSON field {name!r} differs from the declared value.", field=name))
    if field := checks.get("source_refs"):
        error = _source_ref_issue(workspace, obj.get(field), field)
        if error:
            errors.append(error)
    if field := checks.get("artifact_refs"):
        error = _artifact_ref_issue(obj.get(field), field, dependencies)
        if error:
            errors.append(error)
    if ref := checks.get("output_ref"):
        output = output_receipts[ref["step"]]
        for key, field in (("path", ref["path_field"]), ("sha256", ref["sha256_field"])):
            if obj.get(field) != output[key]:
                errors.append(issue(
                    "OUTPUT_REF_MISMATCH",
                    f"JSON field {field!r} must match output {ref['step']!r} recorded in this run.",
                    field=field,
                ))
    return errors


def stage_descriptors(run_id, step, attempt_index=None):
    prefix = f".wbo/runs/{run_id}/staging/{attempt_index}"
    artifacts = {}
    for index, (name, spec) in enumerate(step["artifacts"].items(), start=1):
        artifacts[name] = dict(spec)
        if attempt_index is not None:
            artifacts[name]["stage_path"] = f"{prefix}/artifact-{index}.{spec['format']}"
    return artifacts


def _copy_and_check(workspace, candidate, name, spec, inputs, dependencies, output_receipts):
    try:
        staged = safe_path(workspace, spec["stage_path"])
    except ValueError:
        return None, [issue("INVALID_ARTIFACT_PATH", "Artifact staging path is unsafe.", artifact=name)]
    if not staged.is_file():
        return None, [issue("MISSING_ARTIFACT", f"Required artifact {name!r} is missing.", artifact=name)]

    copied = candidate / staged.name
    try:
        shutil.copyfile(staged, copied)
        checks = spec.get("checks", {})
        if spec["format"] == "csv":
            issues = _csv_issues(copied, checks, inputs)
        else:
            issues = _json_issues(workspace, copied, checks, inputs, dependencies, output_receipts)
        if issues:
            return None, [{**error, "artifact": name} for error in issues]
        return {
            "format": spec["format"],
            "sha256": sha256_file(copied),
            "path": copied.name,
        }, []
    except (ValueError, csv.Error, RecursionError) as exc:
        return None, [issue("INVALID_FORMAT", str(exc), artifact=name)]
    except OSError:
        return None, [issue("ARTIFACT_IO", "Unable to read or copy the staged artifact.", artifact=name)]


def publish_artifacts(workspace, run_id, step, attempt_index, inputs, dependencies, *, output_receipts):
    """Publish a separate snapshot only after all declared files pass."""
    run_dir = safe_path(workspace, f".wbo/runs/{run_id}")
    staged = stage_descriptors(run_id, step, attempt_index)
    outputs = {}
    errors = []
    try:
        with tempfile.TemporaryDirectory(prefix=".action-", dir=run_dir) as folder:
            candidate = Path(folder)
            for name, spec in staged.items():
                result, failures = _copy_and_check(
                    workspace, candidate, name, spec, inputs, dependencies, output_receipts
                )
                errors.extend(failures)
                if result:
                    outputs[name] = result
            if errors:
                return {}, errors
            final = safe_path(run_dir, f"artifacts/{uuid.uuid4().hex}")
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(candidate, final)
    except (OSError, ValueError):
        return {}, [issue("ARTIFACT_IO", "Unable to publish the accepted artifact snapshot.")]

    for name, artifact in outputs.items():
        artifact["artifact_id"] = f"{step['id']}.{name}"
        artifact["path"] = (final / artifact["path"]).relative_to(Path(workspace).absolute()).as_posix()
    return outputs, []


def artifact_issue(workspace, run_id, artifact):
    artifact_id = artifact["artifact_id"]
    try:
        root = safe_path(workspace, f".wbo/runs/{run_id}/artifacts")
        path = safe_path(root, safe_path(workspace, artifact["path"]))
        if path.is_file() and sha256_file(path) == artifact["sha256"]:
            return None
    except (ValueError, OSError):
        pass
    return issue("ARTIFACT_CHANGED", f"Accepted artifact {artifact_id!r} is missing or changed.", artifact=artifact_id)
