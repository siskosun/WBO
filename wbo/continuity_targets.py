"""Opt-in target and threshold checks on one revalidated ledger revision."""
from __future__ import annotations

import re

from .continuity_language import Grammar, INTEGER
from .continuity_schema import alignment, canonical, decimal_value, expression, raw_digest, refs, trust_floor
from .continuity_sets import check_answer, derived_projection, evaluate
from .validation_common import fields, text


def validate_request(request, threshold):
    keys = ("guard_id", "expected_ledger_revision", "source_message_id", "question_text",
            "at_least" if threshold else "text")
    fields(request, required=(*keys, "target_expression"), label="target check")
    for key in keys:
        text(request[key], key)
    if threshold and not re.fullmatch(INTEGER, request["at_least"]):
        raise ValueError("at_least must be an unsigned canonical 1-18 digit string")
    return expression(request["target_expression"], cardinality=True)


def _universes(state, uid):
    return [s for s in state["sets"].values() if s["universe_id"] == uid
            and s["selection"].get("kind") == "universe" and s["definition_status"] != "superseded"]


def _binary(target):
    node = target["set"]
    if "ref" in node:
        return False
    operands = node["operands"] if node["op"] == "intersection" else (node["left"], node["right"])
    return all("ref" in x for x in operands) and len(refs(node)) == 2


def bind_slots(state, question, target, involved):
    """A full parse accounts for every character, including label digits and the threshold."""
    if not _binary(target):
        return "unsupported_target"
    grammar = Grammar(state)
    claim = grammar.parse(question, "count") or grammar.parse(question, "threshold")
    if not claim:
        return "unsupported_question"
    if claim.target != target:
        return "question_target_mismatch"
    uid = state["sets"][next(iter(refs(target)))]["universe_id"]
    universes = _universes(state, uid)
    if claim.universe and (len(universes) != 1 or universes[0]["definition_status"] != "confirmed"):
        return "unconfirmed_universe"
    involved.update(s["set_id"] for s in universes)
    return None


def _supported(state, item, category, assertion):
    expected = canonical(assertion(item, category))
    for evidence in item.get("evidence_refs", []):
        kind = evidence["kind"]
        if kind == "table_cardinality" and category == "fact":
            return True  # lineage was recomputed by _revalidate
        if kind == "registered_source" and evidence["locator"].get("quote") == expected:
            return True
        if kind == "session_message" and evidence.get("quote_sha256") == raw_digest(expected):
            message = state["messages"][evidence["message_id"]]
            if (message.get("source_channel") == "host_prompt"
                    and message["capture_mode"] in ("hash_only", "full")
                    and evidence.get("proof") == message["capture_mode"]):
                return True
    return False


class Ineligible(ValueError):
    """A business refusal, distinct from a malformed request or a storage failure."""


def _strict_bounds(state, target, assertion):
    """Rebuild the feasible interval, including dependencies omitted from a v2 clarify."""
    node = target["set"]
    x, y = node["operands"] if node["op"] == "intersection" else (node["left"], node["right"])
    a, b = x["ref"], y["ref"]
    sa, sb = (state["sets"][sid] for sid in (a, b))
    dependencies = []

    def count(group, *, optional=False):
        if (alignment([sa, sb, group]) or group["entity_grain"] != "account"
                or not _supported(state, group, "set", assertion)):
            raise Ineligible("ineligible_set")
        dependencies.append(group)
        facts = [f for f in state["facts"].values() if f["set_id"] == group["set_id"]
                 and f["measure"]["type"] == "cardinality" and f["state"] != "superseded"]
        if not facts and optional:
            return None
        if len(facts) != 1:
            raise Ineligible("missing_or_duplicate_count")
        f, = facts
        m = f["measure"]
        if (f["state"] != "active" or f.get("assertion_status") != "reported"
                or m["exactness"] != "exact" or m["unit"] != "account"
                or not _supported(state, f, "fact", assertion)):
            raise Ineligible("ineligible_count")
        dependencies.append(f)
        return int(decimal_value(m["value"]))

    na, nb = count(sa), count(sb)
    universes = _universes(state, sa["universe_id"])
    if len(universes) > 1:
        raise Ineligible("ambiguous_universe")
    lo, hi = 0, min(na, nb)
    if universes:
        u = count(universes[0])
        if max(na, nb) > u:
            raise Ineligible("invalid_universe")
        lo = max(0, na + nb - u)

    found = False
    for relation in state["relations"].values():
        if relation["status"] == "superseded":
            continue
        disjoint = relation["relation_type"] == "disjoint"
        pair = ({relation["left_set_id"], relation["right_set_id"]} if disjoint
                else refs(relation["right_expression"]))
        if pair != {a, b}:
            continue
        # Inspect even a skipped, unaligned or uncounted assumption.
        if (found or relation["status"] != "confirmed"
                or not _supported(state, relation, "relation", assertion)):
            raise Ineligible("ineligible_relation")
        dependencies.append(relation)
        found = True
        overlap = 0 if disjoint else count(state["sets"][relation["left_set_id"]], optional=True)
        if overlap is not None:
            if not lo <= overlap <= hi:
                raise Ineligible("inconsistent_relation")
            lo = hi = overlap
    if trust_floor(dependencies)["semantic"] == "disputed":
        raise Ineligible("disputed_evidence")
    if node["op"] == "difference":
        lo, hi = na - hi, na - lo
    return lo, hi, "missing_intersection_cardinality" if found else "missing_relation"


def _refuse(code):
    return {"decision": "not_assessed", "code": code}


def _legacy(state, request, code):
    # The old checker tokenizes Unicode decimal digits but accepts only ASCII
    # in decimal_value. Unsupported prose is a refusal, not a CLI error.
    if any(c.isdecimal() and not c.isascii() for c in request["text"]):
        return {**_refuse(code), "legacy_decision": "not_assessed"}
    result = check_answer({**state, "derived": derived_projection(state)}, request["text"])
    return {"decision": "numeric_only" if result["decision"] != "not_assessed" else "not_assessed",
            "code": code, "legacy_decision": result["decision"]}


def check(state, guard, target, request, threshold, assertion):
    if not _binary(target):
        return _refuse("unsupported_target")
    grammar = Grammar(state)
    question = grammar.parse(request["question_text"], "threshold" if threshold else "count")
    if not question:
        return _refuse("unsupported_question")
    if question.target != target:
        return {"decision": "not_assessed" if threshold else "mismatch", "code": "question_target_mismatch"}
    if threshold and question.value != request["at_least"]:
        return _refuse("threshold_mismatch")
    result = evaluate(state, target)
    decision = guard["decision"]
    if decision != result["decision"]:
        return _refuse("guard_ineligible")
    if not threshold and decision == "conditional_answer":
        return _legacy(state, request, "conditional_answer")
    if decision != "answer" and not (threshold and decision == "clarify" and result.get("code") in
                                     {"missing_relation", "missing_intersection_cardinality"}):
        return _refuse("guard_ineligible")

    try:
        lo, hi, missing = _strict_bounds(state, target, assertion)
    except Ineligible as exc:
        return _refuse(str(exc))
    if decision == "answer":
        if lo != hi or result["result"]["value"] != str(lo) or result["result"]["unit"] != "account":
            return _refuse("inconsistent_answer")
    elif (lo == hi or result["code"] != missing or result["bounds"] != [lo, hi]
          or guard["question_hash"] != raw_digest(result["clarification_question"])):
        return _refuse("inconsistent_clarification")
    if threshold:
        k = int(question.value)
        outcome = {"bounds": [str(lo), str(hi)], "at_least": question.value, "unit": "account"}
        if lo >= k or hi < k:
            return {**outcome, "decision": "yes" if lo >= k else "no", "code": "threshold_determined"}
        return {**outcome, "decision": "needs_evidence", "code": missing,
                "clarification_question": result["clarification_question"]}

    code = grammar.answer_decision(request["text"], target, str(lo))
    if code is None:
        return _legacy(state, request, "unsupported_answer")
    return {"decision": "verified" if code == "target_verified" else "mismatch", "code": code}
