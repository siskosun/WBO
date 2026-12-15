"""Declarative fact-continuity contracts. No natural-language entailment claims."""
from __future__ import annotations
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from .validation_common import fields, ident, text

MEASURES = {"cardinality", "sum", "mean", "median", "ratio", "rate", "retention", "roi", "expected_value"}
EXACTNESS = {"exact", "approximate", "rounded", "expected"}
ORIGINS = {"session_prompt", "registered_source", "tool_result", "model_inference", "model_recounted"}
ALIGN = ("entity_grain", "identity_namespace", "universe_id", "membership_snapshot_id", "analysis_scope")

def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()

def raw_digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def require_list(value, label):
    if not isinstance(value, list):
        raise ValueError(label + " must be a list")
    return value

def _known(value):
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().casefold() not in {"unknown", "null", "none", "n/a"}
    if isinstance(value, dict):
        return bool(value) and all(_known(v) for v in value.values())
    if isinstance(value, list):
        return bool(value) and all(_known(v) for v in value)
    return type(value) in (int, bool)

def validate_set(value):
    fields(value, required=("label", "entity_grain", "identity_namespace", "universe_id", "membership_snapshot_id", "analysis_scope", "selection"),
           optional=("aliases", "evidence_refs", "cohort_ref"), label="EntitySet")
    text(value["label"], "label")
    for key in ALIGN[:-1]:
        if value[key] is not None:
            text(value[key], key)
    for key in ("analysis_scope", "selection"):
        if not isinstance(value[key], dict):
            raise ValueError(key + " must be a mapping")
        canonical(value[key])
    for alias in require_list(value.get("aliases", []), "aliases"):
        text(alias, "alias")
    return dict(value)

def decimal_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", value) or len(value) > 100:
        raise ValueError("Numeric values must be finite decimal strings")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not number.is_finite():
        raise ValueError("Non-finite decimal")
    return number

def validate_fact(value):
    fields(value, required=("set_id", "measure"), optional=("evidence_refs", "metric_id"), label="Fact")
    ident(value["set_id"], "set_id")
    if "metric_id" in value:
        ident(value["metric_id"], "metric_id")
    m = value["measure"]
    fields(m, required=("type", "value", "unit", "exactness"), optional=("precision", "absolute_error_bound"), label="measure")
    if m["type"] not in MEASURES or m["exactness"] not in EXACTNESS:
        raise ValueError("Unsupported measure or exactness")
    text(m["unit"], "unit")
    n = decimal_value(m["value"])
    if m["type"] == "cardinality" and (n < 0 or (m["exactness"] == "exact" and n != n.to_integral_value())):
        raise ValueError("Exact cardinality must be a nonnegative integer")
    if m.get("absolute_error_bound") is not None and decimal_value(m["absolute_error_bound"]) < 0:
        raise ValueError("Negative error bound")
    precision = m.get("precision")
    if precision is not None:
        fields(precision, required=("kind", "value"), label="precision")
        if precision["kind"] not in ("decimal_places", "significant_digits") or type(precision["value"]) is not int or precision["value"] < 0:
            raise ValueError("Invalid precision")
    if m["exactness"] == "exact" and (precision is not None or m.get("absolute_error_bound") not in (None, "0")):
        raise ValueError("Exact value cannot have rounding or uncertainty metadata")
    return dict(value)

def expression(value, depth=0, counter=None, *, cardinality=False):
    if counter is None:
        counter = [0]
    counter[0] += 1
    if depth > 8 or counter[0] > 32:
        raise ValueError("Expression exceeds depth or node limit")
    if not isinstance(value, dict):
        raise ValueError("Expression must be an object")
    if set(value) == {"ref"} and not cardinality:
        return {"ref": ident(value["ref"], "set ref")}
    op = value.get("op")
    if cardinality:
        fields(value, required=("op", "set"), label="target expression")
        if op != "cardinality":
            raise ValueError("Target must be cardinality")
        return {"op": op, "set": expression(value["set"], depth+1, counter)}
    if op == "intersection":
        fields(value, required=("op", "operands"), label="intersection")
        children = require_list(value["operands"], "operands")
        if len(children) != 2:
            raise ValueError("Intersection requires two operands")
        return {"op": op, "operands": sorted([expression(x, depth+1, counter) for x in children], key=canonical)}
    if op == "difference":
        fields(value, required=("op", "left", "right"), label="difference")
        return {"op": op, "left": expression(value["left"], depth+1, counter), "right": expression(value["right"], depth+1, counter)}
    raise ValueError("Unsupported expression")

def refs(expr):
    if "ref" in expr:
        return {expr["ref"]}
    if expr["op"] == "cardinality":
        return refs(expr["set"])
    if expr["op"] == "intersection":
        return refs(expr["operands"][0]) | refs(expr["operands"][1])
    return refs(expr["left"]) | refs(expr["right"])

def validate_relation(value):
    fields(value, required=("relation_type", "left_set_id"), optional=("right_expression", "right_set_id", "evidence_refs"), label="Relation")
    ident(value["left_set_id"], "left_set_id")
    if value["relation_type"] == "set_equals_expression":
        if "right_set_id" in value or "right_expression" not in value:
            raise ValueError("Equality requires right_expression only")
        expr = expression(value["right_expression"])
        if expr.get("op") != "intersection" or any("ref" not in x for x in expr["operands"]):
            raise ValueError("P0 equality supports intersections of two base sets")
        if value["left_set_id"] in refs(expr):
            raise ValueError("Self-referential relation")
        return {**value, "right_expression": expr}
    if value["relation_type"] == "disjoint":
        if "right_expression" in value or "right_set_id" not in value:
            raise ValueError("Disjoint requires right_set_id only")
        a, b = sorted([value["left_set_id"], ident(value["right_set_id"], "right_set_id")])
        if a == b:
            raise ValueError("Disjoint requires distinct sets")
        return {**value, "left_set_id": a, "right_set_id": b}
    raise ValueError("Unsupported relation")

def alignment(sets, *, allow_assumptions=False):
    for key in ALIGN:
        vals = [s.get(key) for s in sets]
        if not all(_known(v) for v in vals):
            return "unknown_" + key
        if len({canonical(v) for v in vals}) != 1:
            return "incompatible_" + key
    allowed = {"confirmed", "assumption"} if allow_assumptions else {"confirmed"}
    if any(s.get("definition_status") not in allowed for s in sets):
        return "unconfirmed_set_definition"
    return None

def fact_key(fact):
    m = fact["measure"]
    return (fact["set_id"], m["type"], m["unit"], fact.get("metric_id", ""))

def evidence_origins(items):
    return sorted({item["origin"] for item in items})

def trust_floor(items):
    result = {}
    order = {"source_integrity": ("not_checked", "hash_verified", "source_pinned"),
             "locator": ("not_checked", "locator_verified"),
             "calculation": ("not_checked", "model_computed", "deterministic_recomputed"),
             "execution": ("not_checked", "agent_reported", "external_verified")}
    for key, levels in order.items():
        applicable = [item.get("verification", {}).get(key, "not_checked") for item in items]
        applicable = [v for v in applicable if v != "not_applicable"]
        result[key] = min(applicable, key=levels.index) if applicable else "not_applicable"
    semantics = [i.get("verification", {}).get("semantic", "not_assessed") for i in items]
    result["semantic"] = "disputed" if "disputed" in semantics else "reviewed" if semantics and all(x == "reviewed" for x in semantics) else "not_assessed"
    return result
