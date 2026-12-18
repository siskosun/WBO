"""Regression pairs and independent finite-set oracles for opt-in checks."""
from __future__ import annotations

import hashlib
import itertools
import json

import pytest

from test_continuity import example, evidence, group, ledger
from wbo.cli import main
from wbo.continuity_language import Grammar
from wbo.continuity_schema import canonical, expression, validate_relation
from wbo.continuity_targets import _strict_bounds


def target(a, b, op="difference"):
    node = ({"op": op, "left": {"ref": a}, "right": {"ref": b}} if op == "difference"
            else {"op": op, "operands": [{"ref": a}, {"ref": b}]})
    return {"op": "cardinality", "set": node}


def bind(store, lid, question, expr, *, strict=True, full=False, reconfirm=False, channel="host_prompt"):
    m = store.capture(lid, question, source_channel=channel, full=full)["object"]
    req = {"question_text": question, "target_expression": expr}
    if strict:
        req["source_message_id"] = m["message_id"]
    result = store.guard(lid, req, reconfirm=reconfirm, reason="test" if reconfirm else None)
    return result, {**req, "source_message_id": m["message_id"], "guard_id": result["guard_id"],
                    "expected_ledger_revision": result["ledger_revision"]}


def confirm(store, lid, relation):
    r = validate_relation(relation)
    return store.add_relation(lid, {**r, "evidence_refs": evidence(store, lid, store._assertion(r, "relation"))})


@pytest.fixture
def counted(ledger):
    store, lid = ledger
    a, b, _, _, _, _, r, _ = example(store, lid)
    confirm(store, lid, r)
    return store, lid, a, b


QUESTION = "属于Group A但不属于Group B的有多少个账号？"
GOOD = "属于 Group A 但不属于 Group B 的有 126 个账号。"


def test_semantic_pairs_and_legacy_fallback(counted):
    s, lid, a, b = counted
    g, req = bind(s, lid, QUESTION, target(a, b))
    assert g["decision"] == "answer"

    def check(answer):
        return s.check_target(lid, {**req, "text": answer})

    assert check(GOOD)["decision"] == "verified"
    assert check("126 accounts are in Group A but not in Group B.")["decision"] == "verified"
    wrong = GOOD.replace("126", "34")
    assert s.answer_check(lid, wrong)["decision"] == "passed"
    for answer, code in [
        (wrong, "answer_value_mismatch"), (GOOD.replace("126", "18"), "answer_value_mismatch"),
        ("在Group B而不在Group A的共126账号", "answer_target_mismatch"),
        ("同时属于Group A和Group B的有126个账号", "answer_target_mismatch"),
        ("126 users are in Group A but not in Group B", "answer_unit_mismatch"),
        (GOOD.replace("个账号", "人"), "answer_unit_mismatch"),
        (GOOD + wrong, "answer_value_mismatch"),
    ]:
        result = check(answer)
        assert (result["decision"], result["code"]) == ("mismatch", code)
    for answer in ["126", "上月" + GOOD, "如果假设成立，" + GOOD, "不是" + GOOD, GOOD + "另有30。",
                   GOOD + GOOD, GOOD + "属于Group B但不属于Group A的有34个账号。",
                   GOOD + "Group A与Group B的交集有18个账号。", GOOD.replace("126", "至少126"), GOOD.replace("126", "约126"),
                   GOOD.replace("个账号", "个样本"), GOOD.replace("126", "126.0")]:
        assert check(answer)["decision"] in {"numeric_only", "not_assessed"}
    x = check("Group A and Group B could be 9999 accounts.")
    assert (x["decision"], x["legacy_decision"]) == ("numeric_only", "mismatch")


def test_intersection_commutes_but_not_difference(ledger):
    s, lid = ledger
    a, _ = group(s, lid, "3月注册", 6)
    b, _ = group(s, lid, "4月活跃", 6)
    i, _ = group(s, lid, "交叉", 3)
    confirm(s, lid, {"relation_type": "set_equals_expression", "left_set_id": i,
                     "right_expression": target(b, a, "intersection")["set"]})
    g, req = bind(s, lid, "3月注册与4月活跃的交集有多少个账号？", target(a, b, "intersection"))
    assert g["decision"] == "answer"
    answer = "同时属于4月活跃和3月注册的有3个账号"
    assert s.check_target(lid, dict(req, text=answer))["decision"] == "verified"
    _, req = bind(s, lid, "在3月注册而不在4月活跃的有多少账号？", target(a, b))
    for wrong in (answer, "在4月活跃而不在3月注册的有3个账号"):
        assert s.check_target(lid, dict(req, text=wrong))["code"] == "answer_target_mismatch"


def test_host_mandatory_even_when_rewriting_both_fields(counted):
    s, lid, a, b = counted
    m = s.capture(lid, QUESTION, source_channel="host_prompt")["object"]
    rewrite = {"question_text": "在Group B而不在Group A的有多少账号？", "target_expression": target(b, a)}
    old = s.guard(lid, rewrite)
    req = dict(rewrite, source_message_id=m["message_id"], expected_ledger_revision=old["ledger_revision"],
               guard_id=old["guard_id"], text="在Group B而不在Group A的有34账号")
    assert s.check_target(lid, req)["code"] == "host_question_mismatch"
    assert s.guard(lid, dict(rewrite, source_message_id=m["message_id"]))["code"] == "host_question_mismatch"
    _, req = bind(s, lid, QUESTION, target(b, a))
    assert s.check_target(lid, dict(req, text=GOOD))["code"] == "question_target_mismatch"
    _, req = bind(s, lid, QUESTION, target(a, b), strict=False, channel="manual")
    assert s.check_target(lid, dict(req, text=GOOD))["code"] == "host_message_required"


def test_stale_reconfirmation_archive_and_hash_fail_closed(counted):
    s, lid, a, b = counted
    _, req = bind(s, lid, QUESTION, target(a, b), full=True)
    req["text"] = GOOD
    for change, code in [({"question_text": QUESTION + " "}, "question_hash_mismatch"),
                         ({"guard_id": "unknown"}, "unknown_guard"),
                         ({"source_message_id": "old"}, "host_message_required"),
                         ({"expected_ledger_revision": "old"}, "stale_guard"),
                         ({"target_expression": target(b, a)}, "target_hash_mismatch")]:
        assert s.check_target(lid, {**req, **change})["code"] == code
    path = s._directory(lid) / "messages" / (hashlib.sha256(QUESTION.encode()).hexdigest() + ".txt")
    path.write_text("changed", encoding="utf-8")
    assert s.check_target(lid, req)["code"] == "host_message_unavailable"
    _, req2 = bind(s, lid, QUESTION, target(a, b), reconfirm=True)
    assert s.check_target(lid, req)["code"] == "stale_guard"
    assert s.check_target(lid, dict(req2, text=GOOD))["code"] == "reconfirmation"
    s.archive(lid, "test")
    assert s.check_target(lid, req)["code"] == "archived"


def test_collision_boundaries_and_original_question_credential(ledger):
    s, lid = ledger
    a, _ = group(s, lid, "Group A", 8)
    b, _ = group(s, lid, "Group B", 7)
    u, _ = group(s, lid, "All", 10, selection={"kind": "universe"})
    group(s, lid, "C", 5)
    expr = target(a, b, "intersection")
    for k, expected in ((0, "yes"), (5, "yes"), (8, "no"), (10, "no"), (7, "needs_evidence")):
        q = f"在「All」中，Are there at least {k} accounts in both Group A and Group B?"
        g, req = bind(s, lid, q, expr)
        assert g["decision"] == "clarify"
        assert u in s.show(lid)["guards"][g["guard_id"]]["dependency_ids"]
        result = s.check_target(lid, dict(req, at_least=str(k)), threshold=True)
        assert result["decision"] == expected and result["bounds"] == ["5", "7"]
        assert s.check_target(lid, dict(req, at_least="17"), threshold=True)["code"] == "threshold_mismatch"
    assert result["clarification_question"] == g["clarification_question"]
    s.consume(lid, g["guard_id"], result["clarification_question"], client="test", session="session")
    assert s.check_target(lid, dict(req, at_least="7"), threshold=True)["code"] == "consumed_guard"


def test_reject_unsupported_and_mixed_grammar(counted):
    s, lid, a, b = counted
    grammar = Grammar(s.show(lid))
    q = "属于Group A但不属于Group B的是否至少有5个账号？"
    assert grammar.parse(q, "threshold").target == target(a, b)
    for k in ["+1", "-1", "5.0", "5万", "5%", "５", "1e3", "05", "1,000", "1"*19]:
        assert not grammar.parse(q.replace("5", k), "threshold")
    for bad in ["超过", "大约", "多于", "不到", "不至少有", "约", "不是", ">", "<", "<=", "以上"]:
        assert not grammar.parse(q.replace("至少有", bad), "threshold")
    for bad in ["一次", "10天", "2个条件", "5人", "5个用户", "5个账号，各自多少"]:
        assert not grammar.parse(q.replace("5个账号", bad), "threshold")
    for bad in [q + QUESTION, "Group A和Group B一共至少5个账号吗？", QUESTION, "上月" + q]:
        assert not grammar.parse(bad, "threshold")
    _, req = bind(s, lid, q, target(a, b))
    for k in ["+5", 5, True, "5.0", "05", "5万", "1"*19]:
        with pytest.raises(ValueError):
            s.check_target(lid, dict(req, at_least=k), threshold=True)



def test_conditional_and_every_relation_must_qualify(ledger):
    s, lid = ledger
    a, b, _, _, _, _, r, _ = example(s, lid)
    rid = s.add_relation(lid, r)["object"]["relation_id"]
    _, req = bind(s, lid, QUESTION, target(a, b))
    assert s.check_target(lid, dict(req, text=GOOD))["decision"] == "numeric_only"
    q = "属于Group A但不属于Group B的是否至少有1个账号？"
    _, req = bind(s, lid, q, target(a, b))
    assert s.check_target(lid, dict(req, at_least="1"), threshold=True)["decision"] == "not_assessed"
    rel = s.show(lid)["relations"][rid]
    s.confirm_relation(lid, rid, evidence(s, lid, s._assertion(rel, "relation")), "verified")
    _, req = bind(s, lid, q, target(a, b))
    assert s.check_target(lid, dict(req, at_least="1"), threshold=True)["decision"] == "yes"
    j, _ = group(s, lid, "Other", 18, membership_snapshot_id="other")
    s.add_relation(lid, dict(r, left_set_id=j))
    g, req = bind(s, lid, q, target(a, b))
    assert g["decision"] == "answer"
    assert s.check_target(lid, dict(req, at_least="1"), threshold=True)["code"] == "ineligible_relation"


@pytest.mark.parametrize("mode", ["assumed_U", "unverified_U", "missing_U", "missing_I", "assumed_I",
                                   "alias", "stale_binding", "withdrawn", "duplicate_count"])
def test_dependency_failures_in_clarify(ledger, mode):
    s, lid = ledger
    a, fa = group(s, lid, "Alpha", 8)
    b, _ = group(s, lid, "Beta", 7)
    data = dict(label="Everyone", entity_grain="account", identity_namespace="synthetic.account",
                universe_id="U", membership_snapshot_id="snapshot", analysis_scope={"period": "test"},
                selection={"kind": "universe"})
    if mode.endswith("_U"):
        if mode != "assumed_U":
            data["evidence_refs"] = evidence(s, lid, s._assertion(data, "set"))
        u = s.add_set(lid, data)["object"]["set_id"]
        if mode != "missing_U":
            item = dict(set_id=u, measure=dict(type="cardinality", value="10", exactness="exact", unit="account"))
            if mode == "assumed_U":
                item["evidence_refs"] = evidence(s, lid, s._assertion(item, "fact"))
            s.add_fact(lid, item)
    elif mode.endswith("_I"):
        data.update(label="Common", selection={"name": "Common"})
        i = s.add_set(lid, {**data, "evidence_refs": evidence(s, lid, s._assertion(data, "set"))})["object"]["set_id"]
        r = dict(relation_type="set_equals_expression", left_set_id=i, right_expression=target(a, b, "intersection")["set"])
        if mode == "assumed_I":
            s.add_relation(lid, r)
        else:
            confirm(s, lid, r)
    elif mode == "alias":
        group(s, lid, "Other", 2, aliases=["alpha"])
    elif mode == "duplicate_count":
        s.add_fact(lid, dict(set_id=a, measure=s.show(lid)["facts"][fa]["measure"]))
    q = "同时属于Alpha和Beta的是否至少有8个账号？"
    g, req = bind(s, lid, q, target(a, b, "intersection"))
    if mode == "stale_binding":
        s.start("new", "test", "session", new=True)
    if mode == "withdrawn":
        mid = s.show(lid)["facts"][fa]["evidence_refs"][0]["message_id"]
        h = s.show(lid)["messages"][mid]["content_sha256"]
        (s._directory(lid) / "messages" / (h + ".txt")).write_text("changed", encoding="utf-8")
    result = s.check_target(lid, dict(req, at_least="8"), threshold=True)
    if mode == "missing_I":
        assert g["code"] == "missing_intersection_cardinality"
        assert result["decision"] == "no"
    else:
        assert result["decision"] == "not_assessed"
        if mode == "withdrawn":
            assert result["code"] == "evidence_changed"


def test_real_cli_read_only_and_exit_codes(counted, capsys):
    store, lid, a, b = counted
    g, req = bind(store, lid, QUESTION, target(a, b))
    path = store.workspace / "request.json"

    def snapshot():
        return {p.relative_to(store.root): (p.stat().st_mtime_ns, p.read_bytes())
                for p in store.root.rglob("*") if p.is_file()}

    def run(data, cmd="target-check", rc=0):
        path.write_text(json.dumps(data), encoding="utf-8")
        before = snapshot()
        assert main(["continuity", cmd, "request.json", "-w", str(store.workspace), "--ledger-id", lid]) == rc
        output = json.loads(capsys.readouterr().out)
        assert snapshot() == before
        return output

    response = run(dict(req, text=GOOD))
    assert response["status"] == "verified" and response["ledger_revision"] == g["ledger_revision"]
    assert run(dict(req, text=GOOD, guard_id="unknown"))["status"] == "not_assessed"
    for number in ("１２６", "١٢٦"):
        assert run(dict(req, text=GOOD.replace("126", number)))["status"] == "not_assessed"
    assert not run(req, rc=2)["ok"]
    q = "Are there at least 126 accounts in Group A but not in Group B?"
    _, req = bind(store, lid, q, target(a, b))
    assert run(dict(req, at_least="126"), "threshold-check")["status"] == "yes"
    assert not run(dict(req, at_least="1e3"), "threshold-check", rc=2)["ok"]


def test_exhaustive_bounds_by_enumerating_actual_sets(ledger):
    # All pairs of subsets including empty, contained, disjoint and equal members.
    # Group by marginals, with and without U, to get the tight interval independently.
    s, lid = ledger
    a, fa = group(s, lid, "Alpha", 0)
    b, fb = group(s, lid, "Beta", 0)
    u, fu = group(s, lid, "All", 4, selection={"kind": "universe"})
    state = s.show(lid)
    sets = [set(i for i in range(4) if mask & (1 << i)) for mask in range(16)]
    for known in (True, False):
        if not known:
            del state["sets"][u], state["facts"][fu]
        for op in ("intersection", "difference"):
            oracle = {}
            for x, y in itertools.product(sets, repeat=2):
                oracle.setdefault((len(x), len(y)), set()).add(len(x & y if op == "intersection" else x - y))
            expr = expression(target(a, b, op), cardinality=True)
            for (na, nb), values in oracle.items():
                if not known:
                    # A second, disjoint copy of the universe can hold every remaining member.
                    x = set(range(na))
                    for y in itertools.combinations(range(8), nb):
                        values.add(len(x & set(y) if op == "intersection" else x - set(y)))
                for fid, n in [(fa, na), (fb, nb)]:
                    fact = state["facts"][fid]
                    fact["measure"]["value"] = str(n)
                    fact["evidence_refs"] = [{"kind": "registered_source",
                                              "locator": {"quote": canonical(s._assertion(fact, "fact"))}}]
                lo, hi, _ = _strict_bounds(state, expr, s._assertion)
                assert values == set(range(lo, hi + 1))
                for k in range(6):
                    assert (lo >= k) == all(v >= k for v in values)
                    assert (hi < k) == all(v < k for v in values)



@pytest.mark.parametrize("alias,phrase", [
    ("Group A与Group B的交集", "Group A与Group B的交集"),
    ("Group A但不属于Group B", "属于Group A但不属于Group B的"),
])
def test_alias_spanning_operator_may_be_a_different_target(counted, alias, phrase):
    s, lid, a, b = counted
    group(s, lid, "Third", 34, aliases=[alias])
    expr = target(a, b, "intersection" if "交集" in phrase else "difference")
    g, req = bind(s, lid, phrase + "是否至少有30个账号？", expr)
    assert g["decision"] == "target_mapping_required"
    assert s.check_target(lid, dict(req, at_least="30"), threshold=True)["decision"] == "not_assessed"
    _, req = bind(s, lid, phrase + "有多少个账号？", expr)
    assert s.check_target(lid, dict(req, text=phrase + "有18个账号。"))["decision"] == "not_assessed"



def test_tool_confirmation_does_not_elevate_strict_evidence(ledger):
    s, lid = ledger
    a, b, _, _, _, _, relation, _ = example(s, lid)
    s.add_relation(lid, relation)
    g, _ = bind(s, lid, QUESTION, target(a, b))
    q = g["clarification_question"]
    s.consume(lid, g["guard_id"], q, client="test", session="session", tool_use_id="t")
    s.confirm_from_tool_answer(lid, tool_use_id="t", question=q, answer="yes", options=["yes", "no"])
    for threshold in (False, True):
        query = QUESTION.replace("有多少", "是否至少有1") if threshold else QUESTION
        g, req = bind(s, lid, query, target(a, b))
        assert g["decision"] == "answer"
        req.update({"at_least": "1"} if threshold else {"text": GOOD})
        assert s.check_target(lid, req, threshold=threshold)["code"] == "ineligible_relation"


def test_no_upgrade_for_unrelated_prompts_self_or_single(counted):
    s, lid, a, b = counted
    for expr in [target(a, a), target(a, a, "intersection"), {"op": "cardinality", "set": {"ref": a}}]:
        g, req = bind(s, lid, QUESTION, expr)
        assert g["code"] == "unsupported_target"
        assert s.check_target(lid, dict(req, text=GOOD))["decision"] == "not_assessed"
    prior = s.capture(lid, QUESTION, source_channel="host_prompt")["object"]
    s.capture(lid, "Another question", source_channel="host_prompt")
    g = s.guard(lid, dict(question_text=QUESTION, target_expression=target(a, b)))
    req = dict(guard_id=g["guard_id"], source_message_id=prior["message_id"], expected_ledger_revision=g["ledger_revision"],
               text=GOOD, question_text=QUESTION, target_expression=target(a, b))
    assert s.check_target(lid, req)["code"] == "host_message_required"


def test_disjoint_and_marginal_correction(ledger):
    s, lid = ledger
    a, old = group(s, lid, "Alpha", 8)
    b, _ = group(s, lid, "Beta", 7)
    confirm(s, lid, dict(relation_type="disjoint", left_set_id=a, right_set_id=b))
    q = "Are there at least 8 accounts in Alpha but not in Beta?"
    _, req = bind(s, lid, q, target(a, b))
    req["at_least"] = "8"
    assert s.check_target(lid, req, threshold=True)["decision"] == "yes"
    value = dict(set_id=a, measure=dict(type="cardinality", value="6", unit="account", exactness="exact"))
    new = s.add_fact(lid, dict(value, evidence_refs=evidence(s, lid, s._assertion(value, "fact"))))["object"]["fact_id"]
    assert s.check_target(lid, req, threshold=True)["code"] == "stale_guard"
    g, req = bind(s, lid, q, target(a, b))
    assert g["decision"] == "block"
    assert s.check_target(lid, dict(req, at_least="8"), threshold=True)["decision"] == "not_assessed"
    replace = {"assert": "supersede", "category": "fact", "old_id": old, "replacement_id": new}
    s.supersede(lid, "fact", old, new, evidence(s, lid, replace), "correction")
    _, req = bind(s, lid, q, target(a, b))
    assert s.check_target(lid, dict(req, at_least="8"), threshold=True)["decision"] == "no"
