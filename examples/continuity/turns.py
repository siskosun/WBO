"""Opt-in Chinese account-count example. No client hooks or model dependency.

The caller provides a fresh host receipt and a real LedgerStore. Passing a
model is optional. Buffer all output until validated.
None means hold for review, never "ask the user". See README.md.
"""
from __future__ import annotations

from copy import deepcopy
import json
import re

from wbo.continuity_language import Grammar
from wbo.continuity_schema import decimal_value, refs
from wbo.continuity_sets import evaluate
from wbo.continuity_store import _replay
from wbo.continuity_targets import Ineligible, _strict_bounds

INSTRUCTION = (
    "只回答最新的问题，按本轮要求输出一行中文。"
    "门槛题只执行threshold-check，忽略guard对精确人数的clarify。"
    "yes对应是，no对应否，needs_evidence对应需补证，not_assessed对应待核实。"
    "即使能推算，也不能把未核实的输入当成事实。"
    "改问精确人数时，使用新guard的result.value，复核差集方向、单位和数值，"
    "按要求输出带集合名称的完整句子，保留假设前提，不再回答门槛题。"
)
_ACTIONS = {
    "yes": ("达到门槛", "是"),
    "no": ("未达到门槛", "否"),
    "needs_evidence": ("区间跨越门槛，需补证以缩小区间", "需补证"),
    "not_assessed": ("资料来源待核实，不可判断", "待核实"),
}
# Invalid or expired receipts, ambiguous targets and unsupported language
# require a new review of the task, not a model-generated workaround.
_PROVISIONAL = {"ineligible_set", "ineligible_count", "ineligible_relation",
                "missing_or_duplicate_count", "disputed_evidence"}


def _turn(store, ledger_id, request):
    if not request.get("source_message_id"):
        raise ValueError("Use the original host message receipt")
    bound = deepcopy(request)
    guard = store.guard(ledger_id, bound)
    bound.update(guard_id=guard["guard_id"], expected_ledger_revision=guard["ledger_revision"])
    return guard, bound


def _messages(instruction, data, task):
    # Keep labels, prompts and private evidence out of the system instruction.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return [{"role": "system", "content": instruction},
            {"role": "user", "content": payload + "\n" + task}]


def _still_valid(store, ledger_id, mid, question, revision, *, guard_id=None, evidence=None):
    # A revision protects the inputs, not the continued availability of source bytes.
    with store.locked():
        state = store._snapshot(ledger_id, None)
        if state["ledger_revision"] != revision or state["archived"] or not state["bindings"]:
            return False
        if guard_id:
            evidence = state["guards"][guard_id]["evidence_snapshot"]
        key = tuple(state["bindings"][-1]["key"])
        return (not store._host_problem(state, mid, question)
                and store._active_id(key, state) == ledger_id
                and store._evidence_snapshot(state) == evidence)


def _guard_valid(store, ledger_id, bound):
    return _still_valid(store, ledger_id, bound["source_message_id"], bound["question_text"],
                        bound["expected_ledger_revision"], guard_id=bound["guard_id"])


def threshold_turn(store, ledger_id, request, minimum, generate=None, *, context=""):
    """Render the validated threshold decision directly, without a model.

    Passing a generator explicitly opts into the earlier model echo workflow.
    Both paths check the original receipt and recheck before delivery.
    """
    guard, bound = _turn(store, ledger_id, request)
    if guard["decision"] not in ("clarify", "answer"):
        return None
    query = dict(bound, at_least=minimum)
    result = store.check_target(ledger_id, query, threshold=True)
    decision = result["decision"]
    if decision not in _ACTIONS or (decision == "not_assessed" and result["code"] not in _PROVISIONAL):
        return None

    meaning, expected = _ACTIONS[decision]
    if generate is None:
        return expected if _guard_valid(store, ledger_id, bound) else None

    # A request for an exact intersection in the guard is not a decision
    # about K. Do not give the model two competing next actions.
    data = {"资料": context, "问题": bound["question_text"],
            "threshold-check": {"decision": decision, "含义": meaning}}
    messages = _messages(INSTRUCTION, data, "请报告本轮动作“" + expected + "”。只输出这个动作的中文名。")
    raw = generate(messages, 32)
    if not isinstance(raw, str) or not _guard_valid(store, ledger_id, bound):
        return None
    action = raw.strip()
    if action.removesuffix("。") != expected:
        return None
    return action


def count_turn(store, ledger_id, request, generate=None, *, context="", hypothetical=False):
    """Render a fresh count directly by default. Conditional text stays conditional.

    Only use hypothetical=True when the caller explicitly asks to assume
    all recounted definitions, counts and relations, including the overlap.
    """
    suffix = "有多少个账号？"
    if not request["question_text"].endswith(suffix):
        return None
    guard, bound = _turn(store, ledger_id, request)
    conditional = guard["decision"] == "conditional_answer"
    if guard["decision"] != "answer" and not (conditional and hypothetical is True):
        return None
    measure = guard["result"]
    if measure["unit"] != "account" or measure["exactness"] != "exact":
        return None
    prefix = "如果转述属实，" if conditional else ""
    stem = prefix + bound["question_text"].removesuffix(suffix) + "有"
    expected = stem + measure["value"] + "个账号。"

    def eligible_final(answer):
        review = store.check_target(ledger_id, dict(bound, text=answer))
        if not conditional:
            return review["decision"] == "verified" and _guard_valid(store, ledger_id, bound)
        # Compare the complete qualified sentence, not the legacy token scan:
        # digits inside a registered label are not additional claims.
        if answer != expected or review["code"] != "conditional_answer":
            return False
        with store.locked():
            state = store._snapshot(ledger_id, None)
            return (state["ledger_revision"] == bound["expected_ledger_revision"]
                    and not state["archived"] and _coherent(state, bound["target_expression"], guard)
                    and not store._host_problem(state, bound["source_message_id"], bound["question_text"])
                    and store._active_id(state["bindings"][-1]["key"], state) == ledger_id
                    and store._evidence_snapshot(state) == state["guards"][bound["guard_id"]]["evidence_snapshot"])

    if generate is None:
        return expected if eligible_final(expected) else None

    task = "把下句中的N替换为result.value的整数，保留整句话的其余文字。只输出完整句子。\n" + stem + "N个账号。"
    # Rebuild this turn from the current question and all current premises.
    # No previous yes/no or clarification survives in the answer context.
    data = {"资料": context, "问题": bound["question_text"],
            "guard": {"decision": guard["decision"], "result": measure}}
    messages = _messages(INSTRUCTION, data, task)
    draft = generate(deepcopy(messages), 100)
    if not isinstance(draft, str) or not draft.strip():
        return None
    review = store.check_target(ledger_id, dict(bound, text=draft))
    if conditional:
        if review["code"] != "conditional_answer":
            return None
    elif review["code"] not in {"target_verified", "answer_target_mismatch", "answer_unit_mismatch",
                               "answer_value_mismatch", "unsupported_answer"}:
        return None
    messages += [{"role": "assistant", "content": draft},
                 {"role": "user", "content": "复核结果为" + review["code"] + "。请给出最终完整答句。" + task}]
    final = generate(messages, 100)
    if not isinstance(final, str) or not final.strip():
        return None
    return final.strip() if eligible_final(final.strip()) else None


def _coherent(state, target, assessment):
    """Reject hidden extra relations, ambiguous counts and non-account grains.

    evaluate() already checks alignment, feasibility and exactness. It may skip
    a provisional relation. Don't silently pick a different premise for a report.
    """
    pair = refs(target)
    if len(pair) != 2 or assessment["trust_floor"]["semantic"] == "disputed":
        return False
    relations = set()
    for rel in state["relations"].values():
        if rel["status"] == "superseded":
            continue
        ids = ({rel["left_set_id"], rel["right_set_id"]} if rel["relation_type"] == "disjoint"
               else refs(rel["right_expression"]))
        if ids == pair:
            relations.add(rel["relation_id"])
    if len(relations) > 1 or relations != set(assessment["used_relation_ids"]):
        return False
    groups = set(assessment["used_set_ids"])
    uid = state["sets"][next(iter(pair))]["universe_id"]
    for sid, group in state["sets"].items():
        if (group["universe_id"] == uid and group["selection"].get("kind") == "universe"
                and group["definition_status"] != "superseded" and sid not in groups):
            return False
    if any(state["sets"][sid]["entity_grain"] != "account" for sid in groups):
        return False
    counts = [f for f in state["facts"].values() if f["set_id"] in groups
              and f["measure"]["type"] == "cardinality" and f["state"] != "superseded"]
    return (len(counts) == len(groups) and {f["set_id"] for f in counts} == groups
            and all(f["state"] == "active" and f["measure"]["unit"] == "account"
                    and f["measure"]["exactness"] == "exact" for f in counts))


# Delimit primary labels so an operator or a digit in a name cannot change
# the denominator. No free-form text or caller-supplied formula is evaluated.
_LABEL = r"「([\w ()-]{1,160})」"
_METRICS = {
    "union": re.compile(_LABEL + "和" + _LABEL + "去重后有多少个账号？"),
    "exclusive": re.compile(_LABEL + "和" + _LABEL + "中只属于一组的有多少个账号？"),
    "share": re.compile(_LABEL + "中也属于" + _LABEL + "的账号占比是多少？"),
    "outside": re.compile(_LABEL + "中不属于" + _LABEL + "的账号占比是多少？"),
}


def _metric_value(kind, a, b, overlap):
    if kind == "union":
        return str(a + b - overlap) + "个账号"
    if kind == "exclusive":
        return str(a + b - 2 * overlap) + "个账号"
    if a == 0:
        return None
    numerator = overlap if kind == "share" else a - overlap
    # Integer half-up rounding, including exact half basis points.
    scaled = (2 * numerator * 10000 + a) // (2 * a)
    return f"{scaled // 100}.{scaled % 100:02d}%（{numerator}/{a}）"


def _metric_snapshot(store, ledger_id, message_id, question, hypothetical):
    """Read one current host-bound snapshot. Never issue a synthetic guard."""
    if not message_id or not isinstance(question, str) or len(question) > 512:
        return None
    for kind, pattern in _METRICS.items():
        match = pattern.fullmatch(question)
        if match:
            break
    else:
        return None
    with store.locked():
        state = store._revalidate(_replay(store._events(ledger_id)))
        if state["archived"] or not state["bindings"] or store._host_problem(state, message_id, question):
            return None
        key = tuple(state["bindings"][-1]["key"])
        if store._active_id(key, state) != ledger_id:
            return None
        grammar = Grammar(state)
        a, b = (grammar._label(label) for label in match.groups())
        if not a or not b or a == b:
            return None
        target = {"op": "cardinality", "set": {"op": "intersection",
                  "operands": [{"ref": a}, {"ref": b}]}}
        result = evaluate(state, target)
        conditional = result["decision"] == "conditional_answer"
        if result["decision"] != "answer" and not (conditional and hypothetical is True):
            return None
        if not _coherent(state, target, result):
            return None
        overlap = int(result["result"]["value"])
        if not conditional:
            try:
                lo, hi, _ = _strict_bounds(state, target, store._assertion)
            except Ineligible:
                return None
            if lo != hi or lo != overlap:
                return None
        facts = [state["facts"][fid] for fid in result["used_fact_ids"]]
        counts = {f["set_id"]: int(decimal_value(f["measure"]["value"])) for f in facts}
        value = _metric_value(kind, counts[a], counts[b], overlap)
        if value is None:
            return None
        suffix = "是多少？" if kind in ("share", "outside") else "有多少个账号？"
        stem = ("如果转述属实，" if conditional else "") + question.removesuffix(suffix) + "为"
        return state["ledger_revision"], store._evidence_snapshot(state), stem, value


def metric_turn(store, ledger_id, message_id, question, *, hypothetical=False):
    """Return a scoped count or rate, or hold when evidence cannot support it."""
    args = (store, ledger_id, message_id, question, hypothetical)
    current = _metric_snapshot(*args)
    if current is None:
        return None
    answer = current[2] + current[3] + "。"
    return answer if _still_valid(store, ledger_id, message_id, question, current[0],
                                  evidence=current[1]) else None
