"""Exact cardinality evaluator; never treats unknown identity as equality."""
from __future__ import annotations
from .continuity_schema import alignment, canonical, decimal_value, expression, refs, trust_floor, evidence_origins

def _block(code, **details):
    return {"decision": "block", "code": code, **details}

def _name(state, sid):
    # Labels are data. Prevent control characters/Markdown or arbitrary question injection.
    label = state["sets"][sid]["label"]
    return "".join(c if c.isalnum() or c in " _-()" else " " for c in label)[:100].strip() or sid

def _count(state, sid):
    candidates = [f for f in state["facts"].values() if f["set_id"] == sid and f["measure"]["type"] == "cardinality" and f["state"] != "superseded"]
    if not candidates:
        return None, "missing_cardinality"
    if any(f["state"] == "disputed" for f in candidates):
        return None, "disputed_cardinality"
    if any(f["measure"]["exactness"] != "exact" for f in candidates):
        return None, "non_exact_cardinality"
    if len({(int(decimal_value(f["measure"]["value"])), f["measure"]["unit"]) for f in candidates}) != 1:
        return None, "ambiguous_cardinality"
    return sorted(candidates, key=lambda f: (f.get("assertion_status") != "reported", f["fact_id"]))[0], None

def _val(fact):
    return int(decimal_value(fact["measure"]["value"]))

def _result(value, facts, sets, relations, unit, conditional):
    items = facts + sets + relations
    relation_conditions = sorted(set(conditional))
    unverified_facts = sorted(f["fact_id"] for f in facts if f.get("assertion_status") != "reported")
    unconfirmed_sets = sorted(s["set_id"] for s in sets if s.get("definition_status") != "confirmed")
    conditional_result = bool(relation_conditions or unverified_facts or unconfirmed_sets)
    return {"decision": "conditional_answer" if conditional_result else "answer",
            "result": {"value": str(value), "unit": unit, "exactness": "exact"},
            "conditional_on": relation_conditions,
            "unverified_fact_ids": unverified_facts, "unconfirmed_set_ids": unconfirmed_sets,
            "used_fact_ids": sorted({f["fact_id"] for f in facts}),
            "used_set_ids": sorted({s["set_id"] for s in sets}),
            "used_relation_ids": sorted({r["relation_id"] for r in relations}),
            "origins": sorted({origin for item in items for origin in item.get("origins", [item["origin"]])}),
            "provenance_refs": sorted({ref for item in items for ref in item.get("provenance_refs", [])}),
            "trust_floor": trust_floor(items), "result_calculation": "deterministic_recomputed"}

def evaluate(state, target):
    target = expression(target, cardinality=True)
    expr = target["set"]
    ids = refs(expr)
    if any(sid not in state["sets"] for sid in ids):
        return _block("unknown_set")
    if "ref" in expr:
        sid = expr["ref"]
        s = state["sets"][sid]
        if s["definition_status"] in ("disputed", "superseded"):
            return _block("inactive_set")
        fact, err = _count(state, sid)
        if err == "missing_cardinality":
            return {"decision": "clarify", "code": err, "clarification_question": "What is the exact cardinality of " + _name(state, sid) + "?", "used_set_ids": [sid]}
        if err:
            return _block(err)
        return _result(_val(fact), [fact], [s], [], fact["measure"]["unit"], [])
    if expr["op"] == "intersection":
        operands = expr["operands"]
    else:
        operands = [expr["left"], expr["right"]]
    if any("ref" not in x for x in operands):
        return _block("nested_expression_not_supported")
    a, b = [x["ref"] for x in operands]
    sa, sb = [state["sets"][x] for x in (a, b)]
    problem = alignment([sa, sb], allow_assumptions=True)
    if problem:
        return _block(problem)
    fa, ea = _count(state, a)
    fb, eb = _count(state, b)
    if ea or eb:
        missing = [sid for sid, err in ((a, ea), (b, eb)) if err == "missing_cardinality"]
        errors = [e for e in (ea, eb) if e and e != "missing_cardinality"]
        if errors:
            return _block(errors[0])
        return {"decision": "clarify", "code": "missing_cardinality", "used_set_ids": [a, b],
                "clarification_question": "What is the exact cardinality of " + _name(state, missing[0]) + "?"}
    na, nb = _val(fa), _val(fb)
    unit = fa["measure"]["unit"]
    if unit != fb["measure"]["unit"]:
        return _block("incompatible_unit")
    facts, sets = [fa, fb], [sa, sb]
    # If U is known as a registered set, check its alignment and exact cardinality.
    uid = sa["universe_id"]
    fu, eu = (None, None)
    universes = [s for s in state["sets"].values() if s["universe_id"] == uid and s["selection"].get("kind") == "universe" and s["definition_status"] != "superseded"]
    if len(universes) > 1:
        return _block("ambiguous_universe_definition")
    if universes:
        su = universes[0]
        if alignment([sa, sb, su], allow_assumptions=True):
            return _block("incompatible_universe_definition")
        fu, eu = _count(state, su["set_id"])
        if eu and eu != "missing_cardinality":
            return _block("invalid_universe_cardinality", cause=eu)
        if fu:
            if fu["measure"]["unit"] != unit:
                return _block("incompatible_universe_unit")
            facts.append(fu)
            sets.append(su)
            if max(na, nb) > _val(fu):
                return _block("set_exceeds_universe")
    lower = max(0, na+nb-_val(fu)) if fu else 0
    upper = min(na, nb)
    if a == b:
        return _result(na if expr["op"] == "intersection" else 0, facts, sets, [], unit, [])
    pair = {a, b}
    candidates = []
    disputed = False
    missing_intersection = False
    for r in state["relations"].values():
        if r["status"] == "superseded":
            continue
        if r["relation_type"] == "disjoint":
            match = {r["left_set_id"], r["right_set_id"]} == pair
            if not match:
                continue
            if r["status"] == "disputed":
                disputed = True
                continue
            candidates.append((0, r, None, None))
        elif refs(r["right_expression"]) == pair:
            if r["status"] == "disputed":
                disputed = True
                continue
            si = state["sets"][r["left_set_id"]]
            problem = alignment([sa, sb, si], allow_assumptions=True)
            if problem:
                if r["status"] == "confirmed":
                    return _block(problem, relation_id=r["relation_id"])
                continue
            fi, err = _count(state, si["set_id"])
            if err == "missing_cardinality":
                missing_intersection = True
                continue
            if err:
                return _block(err)
            if fi["measure"]["unit"] != unit:
                return _block("incompatible_intersection_unit")
            candidates.append((_val(fi), r, fi, si))
    if disputed:
        return _block("disputed_relation")
    confirmed = [c for c in candidates if c[1]["status"] == "confirmed"]
    assumptions = [c for c in candidates if c[1]["status"] == "assumption"]
    if any(not lower <= c[0] <= upper for c in confirmed):
        return _block("intersection_out_of_bounds", bounds=[lower, upper])
    if len({c[0] for c in confirmed}) > 1:
        return _block("conflicting_confirmed_relations")
    usable = confirmed or assumptions
    if usable and len({c[0] for c in usable}) > 1:
        return {"decision": "clarify", "code": "ambiguous_intersection", "used_set_ids": [a, b],
                "clarification_question": "What is the confirmed intersection of " + _name(state, a) + " and " + _name(state, b) + "?"}
    if not usable:
        # Bounds alone may prove a unique answer without an asserted relation.
        if lower == upper:
            return _result(lower if expr["op"] == "intersection" else na-lower, facts, sets, [], unit, [])
        return {"decision": "clarify", "code": "missing_intersection_cardinality" if missing_intersection else "missing_relation",
                "bounds": [lower, upper] if expr["op"] == "intersection" else [na-upper, na-lower],
                "used_set_ids": [a, b],
                "clarification_question": "What is the exact intersection of " + _name(state, a) + " and " + _name(state, b) + "?"}
    intersection, relation, fi, si = sorted(usable, key=lambda c: c[1]["relation_id"])[0]
    if not lower <= intersection <= upper:
        return _block("inconsistent_assumption", bounds=[lower, upper])
    if fi:
        facts.append(fi)
        sets.append(si)
    conditional = [] if confirmed else [relation["relation_id"]]
    result = _result(intersection if expr["op"] == "intersection" else na-intersection, facts, sets, [relation], unit, conditional)
    if conditional:
        result["clarification_question"] = ("Does " + _name(state, si["set_id"]) + " equal the intersection of " + _name(state, a) + " and " + _name(state, b) + "?" if si else
                                            "Are " + _name(state, a) + " and " + _name(state, b) + " disjoint?")
        result["unconfirmed_relations"] = conditional
    return result

def derived_projection(state):
    pairs = set()
    for r in state["relations"].values():
        if r["status"] == "superseded":
            continue
        if r["relation_type"] == "disjoint":
            pair = sorted([r["left_set_id"], r["right_set_id"]])
        else:
            pair = sorted(refs(r["right_expression"]))
        if len(pair) == 2:
            pairs.add(tuple(pair))
    output = []
    for a, b in sorted(pairs):
        for expr in ({"op": "intersection", "operands": [{"ref": a}, {"ref": b}]},
                     {"op": "difference", "left": {"ref": a}, "right": {"ref": b}},
                     {"op": "difference", "left": {"ref": b}, "right": {"ref": a}}):
            target = expression({"op": "cardinality", "set": expr}, cardinality=True)
            output.append({"target_expression": target, **evaluate(state, target)})
    return output


def check_answer(state, answer):
    """Narrow consistency check for numeric tokens in sentences anchored to registered set labels."""
    import re
    if not isinstance(answer, str) or len(answer) > 200000:
        return {"decision": "not_assessed", "code": "invalid_answer"}
    sentences = re.split(r"(?<=[。！？.!?])\s+|\n+", answer)
    claims = []
    checked_numbers = 0
    conditional_markers = re.compile(r"\b(if|assuming|provided|subject to|conditional on)\b|如果|假设|前提|条件是|取决于", re.I)
    for sentence in sentences:
        matched = []
        for sid, group in state["sets"].items():
            if group["definition_status"] in ("superseded", "disputed"):
                continue
            aliases = [a for a in [group["label"], *group.get("aliases", [])] if isinstance(a, str) and len(a) >= 2]
            if any(a.casefold() in sentence.casefold() for a in aliases):
                matched.append(sid)
        if not matched:
            continue
        # Complete bare count claims refer to the named set, not a derived
        # intersection or difference. Unrecognized prose uses the narrow
        # token check below and is not semantic verification.
        direct = []
        for sid in matched:
            group = state["sets"][sid]
            for alias in [group["label"], *group.get("aliases", [])]:
                if not alias:
                    continue
                match = re.fullmatch(
                    r"\s*" + re.escape(alias) +
                    r"(?:\s+(?:has|contains|comprises|totals)\s+|\s*(?:有|共有|共|人数为|数量为|为)\s*)"
                    r"([+-]?\d+(?:\.\d+)?)\s*(?:accounts?|users?|people|persons?|人|位|个账号|个用户)[.。]?\s*",
                    sentence, re.I)
                if match:
                    direct.append((sid, match.group(1)))
        if len(set(direct)) == 1:
            sid, token = direct[0]
            fact, err = _count(state, sid)
            if not err and len(token) <= 100:
                checked_numbers += 1
                code = None
                if decimal_value(token) != decimal_value(fact["measure"]["value"]):
                    code = "wrong_set_cardinality"
                elif (fact.get("assertion_status") != "reported"
                      or state["sets"][sid]["definition_status"] != "confirmed"):
                    code = "missing_conditional_phrase"
                if code:
                    claims.append({"set_ids":[sid], "value":token, "sentence":sentence[:500], "code":code})
                continue
        allowed = set()
        conditional_values = set()
        for fact in state["facts"].values():
            if fact["set_id"] in matched and fact["state"] == "active" and fact["measure"]["type"] == "cardinality" and fact["measure"]["exactness"] == "exact":
                value = str(decimal_value(fact["measure"]["value"]).normalize())
                allowed.add(value)
                if fact.get("assertion_status") != "reported" or state["sets"][fact["set_id"]].get("definition_status") != "confirmed":
                    conditional_values.add(value)
        for item in state.get("derived", []):
            if item.get("decision") not in ("answer", "conditional_answer") or not set(matched) & set(item.get("used_set_ids", [])):
                continue
            if item.get("result", {}).get("exactness") == "exact":
                value = str(decimal_value(item["result"]["value"]).normalize())
                allowed.add(value)
                if item["decision"] == "conditional_answer":
                    conditional_values.add(value)
        numbers = re.findall(r"(?<![\d.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?![\d.])", sentence)
        for token in numbers:
            if len(token) > 100:
                continue
            if re.search(r"\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}\b", sentence) and len(token) == 4 and token.startswith("20"):
                continue
            checked_numbers += 1
            value = str(decimal_value(token).normalize())
            if value not in allowed:
                claims.append({"set_ids": sorted(matched), "value": token, "sentence": sentence[:500], "code": "number_not_in_ledger"})
            elif value in conditional_values and not conditional_markers.search(sentence):
                claims.append({"set_ids": sorted(matched), "value": token, "sentence": sentence[:500], "code": "missing_conditional_phrase"})
    return {"decision": "mismatch" if claims else "passed" if checked_numbers else "not_assessed",
            "code": "unmatched_numeric_claim" if claims else "anchored_values_checked" if checked_numbers else "no_numeric_claim_assessed",
            "claims": claims}
