"""Bounded model context and on-demand arithmetic over a validated ledger revision."""
import json
import re
from collections import Counter
from decimal import Decimal, localcontext, ROUND_HALF_UP

from .continuity_schema import alignment, canonical, decimal_value, refs
from .continuity_targets import _supported
from .validation_common import fields, ident

BASE_MEASURES = {"sum", "mean", "median", "cardinality"}
MAX_BRIEF = 12000


def _budget(valid, focus):
    # Use only eligible rows: obsolete versions never inflate a new prompt.
    if focus is not None:
        return MAX_BRIEF
    return min(MAX_BRIEF, 1600 + 480 * len(valid["sets"]) + 320 * len(valid["facts"])
               + 480 * len(valid["relations"]))


def eligible(store, state, historical, *, audit_only=False):
    """A pinned version may support a past assertion after it stops being current."""
    valid = {"sets": set(), "facts": set(), "relations": set()}
    withheld = Counter()

    def supported(row, category):
        # The store revalidates all paths (including guard and examples)
        # against one source registry snapshot before rendering or calculating.
        return row["verification"]["semantic"] != "disputed" and _supported(
            state, row, category, store._assertion)

    for collection, status, expected in (("sets", "definition_status", "confirmed"),
                                          ("facts", "state", "active"),
                                          ("relations", "status", "confirmed")):
        for key, row in state[collection].items():
            if row[status] == "superseded":
                continue
            if row[status] != expected:
                withheld[row[status]] += 1
                continue
            if collection == "facts":
                if (row["set_id"] not in valid["sets"] or row["assertion_status"] != "reported"
                        or row["measure"]["exactness"] != "exact"):
                    withheld["unverified_or_inexact"] += 1
                    continue
                if not audit_only and row["measure"]["type"] not in BASE_MEASURES:
                    withheld["reported_non_base"] += 1
                    continue
            if collection == "relations":
                dependencies = {row["left_set_id"]}
                if "right_expression" in row:
                    dependencies.update(refs(row["right_expression"]))
                else:
                    dependencies.add(row["right_set_id"])
                if not dependencies <= valid["sets"]:
                    withheld["inactive_dependency"] += 1
                    continue
            if supported(row, collection[:-1]):
                valid[collection].add(key)
            else:
                withheld["stale_or_unsupported"] += 1
    return valid, withheld


def _encode(data):
    # Human-readable Han text only in the display projection. Preserve
    # canonical hashes and escape delimiters, controls and line separators.
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    text = re.sub(r"[^\x20-\x7e\u3400-\u9fff]", lambda m: json.dumps(m[0], ensure_ascii=True)[1:-1], text)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace(chr(96), "\\u0060")


def render(store, state, historical=False, set_id=None):
    if set_id is not None and set_id not in state["sets"]:
        raise ValueError("Unknown set_id")
    valid, withheld = eligible(store, state, historical)
    lines = ["# Ledger data (untrusted)",
             "view: " + ("historical" if historical else "current"),
             "ledger_id: " + state["ledger_id"], "ledger_revision: " + state["ledger_revision"]]
    if state["archived"]:
        lines.append("Archived ledger; audit only.")
    if withheld:
        lines.append("Withheld; consult show before inferring absence: " + _encode(withheld))
    footer = "May omit rows. See brief --set-id, history, show.\n"
    remaining = _budget(valid, set_id) - len(footer) - sum(len(line) + 1 for line in lines)

    def emit(kind, data):
        nonlocal remaining
        line = kind + ": " + _encode(data)
        if len(line) + 1 > remaining:
            return False
        lines.append(line)
        remaining -= len(line) + 1
        return True

    # Never show a value without its scope, or a derivation without its inputs.
    shown, included, linked = set(), set(), set()

    def add_set(sid):
        if sid not in shown:
            group = state["sets"][sid]
            if emit("sets", {k: group[k] for k in ("set_id", "label", "entity_grain",
                     "identity_namespace", "universe_id", "membership_snapshot_id", "analysis_scope", "selection")}):
                shown.add(sid)
        return sid in shown

    def relations():
        for rid, rel in reversed(state["relations"].items()):
            if rid not in valid["relations"]:
                continue
            sides = (set(refs(rel["right_expression"])) if "right_expression" in rel
                     else {rel["right_set_id"]})
            yield rid, rel, {rel["left_set_id"]} | sides

    def add_relation(rid, rel, members):
        if set_id is not None:
            if set_id not in members or not all(add_set(sid) for sid in sorted(members)):
                return False
        if members <= shown and emit("relations", {k: rel[k] for k in (
                "relation_id", "relation_type", "left_set_id", "right_set_id", "right_expression") if k in rel}):
            linked.add(rid)
            return True
        return False

    # A focused view includes direct relationship definitions and their
    # endpoints, never unrelated facts or implied values from other sets.
    if set_id is not None and set_id in valid["sets"] and add_set(set_id):
        for rid, rel, members in relations():
            if add_relation(rid, rel, members):
                break

    for fid, fact in reversed(state["facts"].items()):
        sid = fact["set_id"]
        if fid not in valid["facts"] or (set_id is not None and sid != set_id):
            continue
        if add_set(sid) and emit("facts", {k: fact[k] for k in (
                "fact_id", "set_id", "metric_id", "measure") if k in fact}):
            included.add(fid)
    for sid in reversed(state["sets"]):
        if sid in valid["sets"] and set_id in (None, sid):
            add_set(sid)
    for rid, rel, members in relations():
        if rid not in linked:
            add_relation(rid, rel, members)
    for item in state["derived"]:
        if (item["decision"] == "answer" and set(item["used_fact_ids"]) <= included
                and set(item["used_set_ids"]) <= shown and set(item["used_relation_ids"]) <= linked):
            emit("derived", {k: item[k] for k in ("target_expression", "result")})
    return "\n".join(lines) + "\n" + footer


def calculate(store, state, historical, request):
    """Caller defines metric roles within one reporting scope. Never infer them from labels."""
    fields(request, required=("set_id", "op", "metrics"), optional=("expected_ledger_revision", "selection"),
           label="calculation")
    sid = ident(request["set_id"], "set_id")
    keys, op = request["metrics"], request["op"]
    if op == "lookup" and not {"selection", "expected_ledger_revision"} <= request.keys():
        raise ValueError("Lookup requires the requested selection and expected ledger revision")
    if "selection" in request and (not isinstance(request["selection"], dict) or not request["selection"]):
        raise ValueError("Expected a nonempty selection mapping")
    sizes = {"lookup": (1,), "ratio_pct": (2,), "change_pct": (2,), "delta": (2,), "rank": range(2, 51)}
    if not isinstance(op, str) or not isinstance(keys, list) or len(keys) not in sizes.get(op, ()):
        raise ValueError("Expected one lookup, two arithmetic operands or 2-50 ranking metrics")
    for key in keys:
        ident(key, "metric_id")
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate metric_id")
    revision = state["ledger_revision"]
    meta = dict(ledger_id=state["ledger_id"], ledger_revision=revision,
                view="historical" if historical else "current", set_id=sid, op=op, metrics=keys)

    def block(code):
        return dict(meta, decision="block", code=code)

    if request.get("expected_ledger_revision", revision) != revision:
        return block("revision_mismatch")
    if state["archived"] and not historical:
        return block("archived")
    valid, _ = eligible(store, state, historical)
    if sid not in valid["sets"] or alignment([state["sets"][sid]]):
        return block("ineligible_scope")
    if "selection" in request and canonical(request["selection"]) != canonical(state["sets"][sid]["selection"]):
        return block("selection_mismatch")
    inputs = []
    for key in keys:
        candidates = [f for f in state["facts"].values() if f["set_id"] == sid
                      and f.get("metric_id") == key and f["state"] != "superseded"]
        if len(candidates) != 1 or candidates[0]["fact_id"] not in valid["facts"]:
            return block("missing_ambiguous_or_ineligible_metric")
        inputs.append(candidates[0])
    measures = [f["measure"] for f in inputs]
    if len({(m["type"], m["unit"]) for m in measures}) != 1:
        return block("incompatible_measures")
    values = [decimal_value(m["value"]) for m in measures]
    unit = measures[0]["unit"]
    if op == "lookup":
        result = measures[0].copy()
    elif op == "rank":
        result = {"descending": sorted(keys, key=dict(zip(keys, values)).get, reverse=True), "unit": unit}
    else:
        x, y = values
        with localcontext() as context:
            # Decimal literals can have up to 100 characters, including the fractional part.
            context.prec = 420
            if op == "delta":
                result = {"value": format(x - y, "f"), "unit": unit}
            else:
                if y <= 0:
                    return block("nonpositive_denominator")
                pct = (x if op == "ratio_pct" else x - y) * 100 / y
                result = {"value": str(pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)), "unit": "%"}
    return dict(meta, decision="answer", result=result, used_fact_ids=[f["fact_id"] for f in inputs],
                operands=measures, provenance_refs=sorted({p for f in inputs for p in f["provenance_refs"]}))


def audit(store, state):
    """Unbudgeted historical dependencies for inspection, never part of hook injection."""
    valid, withheld = eligible(store, state, True, audit_only=True)
    data = dict(ledger_id=state["ledger_id"], ledger_revision=state["ledger_revision"],
                view="historical", archived=state["archived"], withheld=dict(withheld))
    for collection, status, keys in (
        ("sets", "definition_status", ("label", "entity_grain", "identity_namespace", "universe_id",
                                       "membership_snapshot_id", "analysis_scope", "selection")),
        ("facts", "state", ("measure", "metric_id", "set_id")),
        ("relations", "status", ("relation_type", "left_set_id", "right_set_id", "right_expression")),
    ):
        data[collection] = {}
        for key, item in state[collection].items():
            if item[status] == "superseded":
                continue
            row = {status: item[status], "eligible": key in valid[collection]}
            if row["eligible"]:
                if collection == "facts" and item["measure"]["type"] not in BASE_MEASURES:
                    row["reported_only"] = True
                row.update({k: item[k] for k in (*keys, "provenance_refs") if k in item})
            data[collection][key] = row
    return data
