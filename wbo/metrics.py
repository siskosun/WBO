from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

from .filesystem import is_platform_metadata

from .util import safe_path

METRIC_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}\.[a-z][a-z0-9_.-]{0,79}$")
AGGREGATIONS = {"sum", "avg", "min", "max", "count", "count_distinct", "first"}


def _filter_norm(value):
    if value is None:
        return ()
    items = value if isinstance(value, list) else [value]
    out = []
    for item in items:
        if isinstance(item, bool):
            out.append("true" if item else "false")
        else:
            out.append(str(item).strip())
    return tuple(sorted(out))


def formula_signature(formula: str):
    from .report_numeric import parse_formula_ast

    tree, literals = parse_formula_ast(formula)

    def _sig(node):
        if isinstance(node, ast.Expression):
            return _sig(node.body)
        if isinstance(node, ast.Name):
            if node.id in literals:
                val = literals[node.id]
                norm = "0" if val == 0 else format(val.normalize(), "f")
                return ("num", norm)
            return ("var", node.id)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.UAdd):
                return _sig(node.operand)
            if isinstance(node.op, ast.USub):
                return ("neg", _sig(node.operand))
        if isinstance(node, ast.BinOp):
            left = _sig(node.left)
            right = _sig(node.right)
            if isinstance(node.op, ast.Add):
                return ("add", *sorted((left, right), key=repr))
            if isinstance(node.op, ast.Mult):
                return ("mul", *sorted((left, right), key=repr))
            if isinstance(node.op, ast.Sub):
                return ("sub", left, right)
            if isinstance(node.op, ast.Div):
                return ("div", left, right)
        raise ValueError("Unsupported AST node in formula signature")

    used_vars = {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id not in literals
    }
    return _sig(tree), used_vars


def _validate_metric_entry(entry, origin_label, allowed_prefixes=None):
    errors = []
    if not isinstance(entry, dict):
        return None, [f"{origin_label}: metric entry must be a mapping"]
    metric_id = entry.get("id")
    if not isinstance(metric_id, str) or not METRIC_ID_RE.fullmatch(metric_id):
        errors.append(f"{origin_label}: invalid metric id {metric_id!r} (expected '<namespace>.<name>')")
        return None, errors
    prefix = metric_id.split(".", 1)[0]
    if allowed_prefixes is not None and prefix not in allowed_prefixes:
        errors.append(
            f"{origin_label}: metric {metric_id!r} namespace {prefix!r} is not permitted here "
            f"(allowed: {sorted(allowed_prefixes)})"
        )
    title = entry.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{origin_label}: metric {metric_id!r} requires a non-empty title")
    unit = entry.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        errors.append(f"{origin_label}: metric {metric_id!r} requires a non-empty unit")
    approved_formula = entry.get("approved_formula")
    if not isinstance(approved_formula, str) or not approved_formula.strip():
        errors.append(f"{origin_label}: metric {metric_id!r} requires a non-empty approved_formula")
        formula_vars = set()
    else:
        try:
            _, formula_vars = formula_signature(approved_formula)
        except ValueError as exc:
            errors.append(f"{origin_label}: metric {metric_id!r} has invalid approved_formula: {exc}")
            formula_vars = set()

    inputs = entry.get("inputs")
    if not isinstance(inputs, dict) or not inputs:
        errors.append(f"{origin_label}: metric {metric_id!r} requires a non-empty inputs mapping")
        inputs = {}
    else:
        for role, spec in inputs.items():
            if not isinstance(role, str) or not role.isidentifier() or role.startswith("__lit_"):
                errors.append(f"{origin_label}: metric {metric_id!r} has invalid input role {role!r}")
                continue
            if not isinstance(spec, dict):
                errors.append(f"{origin_label}: metric {metric_id!r} input {role!r} must be a mapping")
                continue
            aggs = spec.get("allowed_aggregations")
            if aggs is not None:
                if not isinstance(aggs, list) or not aggs or any(a not in AGGREGATIONS for a in aggs):
                    errors.append(
                        f"{origin_label}: metric {metric_id!r} input {role!r} has invalid allowed_aggregations"
                    )
            cols = spec.get("allowed_columns")
            if cols is not None:
                if not isinstance(cols, list) or not cols or any(not isinstance(c, str) or not c.strip() for c in cols):
                    errors.append(f"{origin_label}: metric {metric_id!r} input {role!r} has invalid allowed_columns")
            rfv = spec.get("required_filter_values")
            if rfv is not None and not isinstance(rfv, dict):
                errors.append(
                    f"{origin_label}: metric {metric_id!r} input {role!r} required_filter_values must be a mapping"
                )
            rfs = spec.get("required_filters")
            if rfs is not None and (not isinstance(rfs, list) or any(not isinstance(x, str) or not x.strip() for x in rfs)):
                errors.append(f"{origin_label}: metric {metric_id!r} input {role!r} required_filters must be string list")
            if "allow_literal" in spec and not isinstance(spec["allow_literal"], bool):
                errors.append(f"{origin_label}: metric {metric_id!r} input {role!r} allow_literal must be boolean")

    if formula_vars and inputs and formula_vars != set(inputs):
        errors.append(
            f"{origin_label}: metric {metric_id!r} approved_formula variables {sorted(formula_vars)} "
            f"must match declared input roles {sorted(inputs)}"
        )

    for list_key in ("required_filters", "align_filters"):
        val = entry.get(list_key)
        if val is not None and (not isinstance(val, list) or any(not isinstance(x, str) or not x.strip() for x in val)):
            errors.append(f"{origin_label}: metric {metric_id!r} {list_key} must be a list of non-empty strings")

    derives = entry.get("derives_from")
    if derives is not None and (not isinstance(derives, str) or not METRIC_ID_RE.fullmatch(derives)):
        errors.append(f"{origin_label}: metric {metric_id!r} derives_from must be a valid metric id")

    for bound_key in ("min_decimals", "max_decimals"):
        if bound_key in entry:
            bval = entry[bound_key]
            if isinstance(bval, bool) or not isinstance(bval, int) or not 0 <= bval <= 12:
                errors.append(f"{origin_label}: metric {metric_id!r} {bound_key} must be an integer from 0 to 12")
    if (
        isinstance(entry.get("min_decimals"), int)
        and isinstance(entry.get("max_decimals"), int)
        and not isinstance(entry.get("min_decimals"), bool)
        and not isinstance(entry.get("max_decimals"), bool)
        and entry["min_decimals"] > entry["max_decimals"]
    ):
        errors.append(f"{origin_label}: metric {metric_id!r} min_decimals cannot exceed max_decimals")

    normalized = dict(entry)
    normalized["origin"] = origin_label
    return normalized, errors


def _load_metrics_from_dir(directory: Path, origin_prefix: str, allowed_prefixes=None):
    metrics = {}
    errors = []
    if not directory.exists():
        return metrics, errors
    if directory.is_symlink():
        return metrics, [f"{origin_prefix}: symbolic-link metrics directory is not allowed"]
    files = sorted(list(directory.rglob("*.yaml")) + list(directory.rglob("*.yml")))
    for path in files:
        if is_platform_metadata(path):
            continue
        rel = f"{origin_prefix}/{path.relative_to(directory).as_posix()}"
        if path.is_symlink():
            errors.append(f"{rel}: symbolic-link metric file is not allowed")
            continue
        try:
            payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            errors.append(f"{rel}: invalid YAML ({exc})")
            continue
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            errors.append(f"{rel}: metric file must be a mapping with schema_version: 1")
            continue
        items = payload.get("metrics")
        if not isinstance(items, list) or not items:
            errors.append(f"{rel}: metrics must be a non-empty list")
            continue
        for item in items:
            parsed, item_errors = _validate_metric_entry(item, rel, allowed_prefixes=allowed_prefixes)
            errors.extend(item_errors)
            if parsed is not None:
                mid = parsed["id"]
                if mid in metrics:
                    errors.append(f"{rel}: duplicate metric id {mid!r} (already defined in {metrics[mid]['origin']})")
                else:
                    metrics[mid] = parsed
    return metrics, errors


def load_metrics_catalog(workspace, *, plugin_sources=None):
    """Load and validate merged authoritative metrics from active plugins and workspace metrics/."""
    workspace = Path(workspace).resolve()
    catalog = {}
    errors = []
    claimed_namespaces = set()

    if plugin_sources is None:
        try:
            from .plugins import active_plugin_metric_sources

            plugin_sources = active_plugin_metric_sources(workspace)
        except ImportError:
            plugin_sources = []

    for source in plugin_sources:
        plugin_id = source["plugin_id"]
        layer = source["layer"]
        metrics_dir = source["metrics_dir"]
        allowed = {"canonical", plugin_id} if layer == "baseline" else {plugin_id}
        claimed_namespaces.update(allowed)
        loaded, dir_errors = _load_metrics_from_dir(
            metrics_dir, f"plugin:{plugin_id}/metrics", allowed_prefixes=allowed
        )
        errors.extend(dir_errors)
        for mid, entry in loaded.items():
            entry["plugin_id"] = plugin_id
            entry["layer"] = layer
            if mid in catalog:
                errors.append(
                    f"{entry['origin']}: metric {mid!r} conflicts with {catalog[mid]['origin']}"
                )
            else:
                catalog[mid] = entry

    local_dir = safe_path(workspace, "metrics")
    if local_dir.exists():
        loaded, dir_errors = _load_metrics_from_dir(local_dir, "metrics", allowed_prefixes=None)
        errors.extend(dir_errors)
        for mid, entry in loaded.items():
            prefix = mid.split(".", 1)[0]
            if prefix in claimed_namespaces:
                errors.append(
                    f"{entry['origin']}: workspace metric {mid!r} cannot override plugin namespace {prefix!r}"
                )
                continue
            entry["plugin_id"] = None
            entry["layer"] = "workspace"
            if mid in catalog:
                errors.append(f"{entry['origin']}: duplicate metric id {mid!r}")
            else:
                catalog[mid] = entry

    # Verify derives_from references and detect cycles
    for mid, entry in catalog.items():
        parent = entry.get("derives_from")
        if not parent:
            continue
        if parent not in catalog:
            errors.append(f"{entry['origin']}: metric {mid!r} derives_from unknown metric {parent!r}")
            continue
        seen = {mid}
        curr = parent
        while curr and curr in catalog:
            if curr in seen:
                errors.append(f"{entry['origin']}: metric {mid!r} creates a derives_from cycle")
                break
            seen.add(curr)
            curr = catalog[curr].get("derives_from")

    return {"metrics": catalog, "errors": errors, "ok": not errors}


def enforce_metric_contract(check: dict, catalog: dict, *, disabled_plugin_ids=()):
    """Validate and normalize a report numeric check against its referenced authoritative metric."""
    metric_id = check.get("metric_id")
    if metric_id is None:
        return check
    check_id = check.get("id", "(unknown)")
    if not isinstance(metric_id, str) or not METRIC_ID_RE.fullmatch(metric_id):
        raise ValueError(f"Check {check_id!r} has invalid metric_id: {metric_id!r}")
    prefix = metric_id.split(".", 1)[0]
    if prefix in set(disabled_plugin_ids) and metric_id not in catalog:
        raise ValueError(
            f"Check {check_id!r} references metric {metric_id!r} from disabled plugin {prefix!r}"
        )
    metric = catalog.get(metric_id)
    if metric is None:
        raise ValueError(f"Check {check_id!r} references unknown metric_id: {metric_id!r}")

    effective = dict(check)
    expected_unit = metric["unit"].strip()
    actual_unit = effective.get("unit")
    if actual_unit is None:
        effective["unit"] = expected_unit
    elif not isinstance(actual_unit, str) or actual_unit.strip() != expected_unit:
        raise ValueError(
            f"Check {check_id!r} unit {actual_unit!r} does not match metric {metric_id!r} approved unit {expected_unit!r}"
        )

    decimals = effective.get("decimals", 2)
    if not isinstance(decimals, bool) and isinstance(decimals, int):
        if "min_decimals" in metric and decimals < metric["min_decimals"]:
            raise ValueError(
                f"Check {check_id!r} decimals={decimals} is below metric {metric_id!r} min_decimals={metric['min_decimals']}"
            )
        if "max_decimals" in metric and decimals > metric["max_decimals"]:
            raise ValueError(
                f"Check {check_id!r} decimals={decimals} exceeds metric {metric_id!r} max_decimals={metric['max_decimals']}"
            )

    approved_formula = metric["approved_formula"]
    if effective.get("formula") is None:
        effective["formula"] = approved_formula
    else:
        approved_sig, _ = formula_signature(approved_formula)
        actual_sig, _ = formula_signature(effective["formula"])
        if actual_sig != approved_sig:
            raise ValueError(
                f"Check {check_id!r} formula {effective['formula']!r} does not match metric {metric_id!r} "
                f"approved formula {approved_formula!r}"
            )

    inputs = effective.get("inputs")
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError(f"Check {check_id!r} must define inputs matching metric {metric_id!r}")
    expected_roles = set(metric["inputs"])
    actual_roles = set(inputs)
    if actual_roles != expected_roles:
        raise ValueError(
            f"Check {check_id!r} input roles {sorted(actual_roles)} do not match metric {metric_id!r} "
            f"required roles {sorted(expected_roles)}"
        )

    metric_req_filters = set(metric.get("required_filters") or [])
    for role, contract in metric["inputs"].items():
        inp = inputs[role]
        if not isinstance(inp, dict):
            raise ValueError(f"Check {check_id!r} input {role!r} must be a mapping")
        if "value" in inp:
            if not contract.get("allow_literal", False):
                raise ValueError(
                    f"Check {check_id!r} input {role!r} cannot use a literal value for metric {metric_id!r}"
                )
            continue
        allowed_aggs = contract.get("allowed_aggregations")
        if allowed_aggs is not None and inp.get("aggregation") not in allowed_aggs:
            raise ValueError(
                f"Check {check_id!r} input {role!r} aggregation {inp.get('aggregation')!r} is not allowed "
                f"for metric {metric_id!r} (expected one of {allowed_aggs})"
            )
        allowed_cols = contract.get("allowed_columns")
        if allowed_cols is not None and inp.get("column") not in allowed_cols:
            raise ValueError(
                f"Check {check_id!r} input {role!r} column {inp.get('column')!r} is not allowed "
                f"for metric {metric_id!r} (expected one of {allowed_cols})"
            )
        inp_filters = inp.get("filters") if isinstance(inp.get("filters"), dict) else {}
        req_dims = metric_req_filters | set(contract.get("required_filters") or [])
        missing_dims = sorted(d for d in req_dims if not _filter_norm(inp_filters.get(d)))
        if missing_dims:
            raise ValueError(
                f"Check {check_id!r} input {role!r} is missing required dimension filters {missing_dims} "
                f"for metric {metric_id!r}"
            )
        for fk, allowed_val in (contract.get("required_filter_values") or {}).items():
            actual_norm = _filter_norm(inp_filters.get(fk))
            allowed_norm = _filter_norm(allowed_val)
            if not actual_norm or not set(actual_norm).issubset(set(allowed_norm)):
                raise ValueError(
                    f"Check {check_id!r} input {role!r} filter {fk!r}={inp_filters.get(fk)!r} "
                    f"violates metric {metric_id!r} role constraint (allowed: {list(allowed_norm)})"
                )

    for dim in metric.get("align_filters") or []:
        observed = {}
        for role in sorted(expected_roles):
            inp = inputs[role]
            if isinstance(inp, dict) and "value" not in inp:
                inp_filters = inp.get("filters") if isinstance(inp.get("filters"), dict) else {}
                observed[role] = _filter_norm(inp_filters.get(dim))
        if len(observed) >= 2:
            distinct_vals = set(observed.values())
            if () in distinct_vals or len(distinct_vals) > 1:
                raise ValueError(
                    f"Check {check_id!r} has misaligned filter dimension {dim!r} across inputs "
                    f"for metric {metric_id!r}: {observed}"
                )

    return effective
