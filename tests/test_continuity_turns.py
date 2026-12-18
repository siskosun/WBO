"""The opt-in example must check the actual output and preserve evidence state."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path

import pytest

from test_continuity import evidence, example, group, ledger
from test_continuity_targets import confirm, target

# Examples live in the source checkout and are not an installed package.
example_module = run_path(str(Path(__file__).resolve().parents[1] / "examples" / "continuity" / "turns.py"))
INSTRUCTION = example_module["INSTRUCTION"]
count_turn = example_module["count_turn"]
metric_turn = example_module["metric_turn"]
threshold_turn = example_module["threshold_turn"]


def request(store, lid, question, expr):
    msg = store.capture(lid, question, source_channel="host_prompt")["object"]
    return dict(question_text=question, source_message_id=msg["message_id"], target_expression=expr)


class Model:
    def __init__(self, *answers):
        self.answers = iter(answers)
        self.calls = []

    def __call__(self, messages, limit):
        assert messages[0] == {"role": "system", "content": INSTRUCTION}
        self.calls.append((deepcopy(messages), limit))
        return next(self.answers)


@pytest.mark.parametrize("k,expected,wrong", [
    ("92", "是", "需补证"), ("145", "否", "需补证"), ("93", "需补证", "是"),
])
def test_single_threshold_action_and_no_silent_repair(ledger, k, expected, wrong):
    s, lid = ledger
    a, _ = group(s, lid, "甲组", 144)
    b, _ = group(s, lid, "乙组", 52)
    r = request(s, lid, f"属于甲组但不属于乙组的是否至少有{k}个账号？", target(a, b))
    before = deepcopy(r)
    model = Model(expected + "。", wrong, "是，但还需要您再确认一次。")
    assert threshold_turn(s, lid, r, k, model) == expected + "。"
    assert r == before
    first, budget = model.calls[0]
    assert budget == 32 and len(first) == 2
    assert r["question_text"] in first[1]["content"]
    assert "clarification_question" not in first[1]["content"]
    assert "missing_relation" not in first[1]["content"]
    assert not s.show(lid)["consumed"]
    assert threshold_turn(s, lid, r, k, model) is None
    assert threshold_turn(s, lid, r, k, model) is None


def test_wrong_k_or_rewritten_target_stops_before_generation(ledger):
    s, lid = ledger
    a, _ = group(s, lid, "甲组", 14)
    b, _ = group(s, lid, "乙组", 2)
    req = request(s, lid, "属于甲组但不属于乙组的是否至少有3个账号？", target(a, b))
    model = Model()
    assert threshold_turn(s, lid, req, "4", model) is None
    assert threshold_turn(s, lid, dict(req, target_expression=target(b, a)), "3", model) is None
    assert threshold_turn(s, lid, dict(req, question_text=req["question_text"] + " "), "3", model) is None
    with pytest.raises(ValueError):
        threshold_turn(s, lid, dict(req, source_message_id=""), "3", model)
    assert not model.calls


def test_decision_invalidated_during_inference(ledger):
    s, lid = ledger
    a, _ = group(s, lid, "甲组", 14)
    b, _ = group(s, lid, "乙组", 2)
    req = request(s, lid, "属于甲组但不属于乙组的是否至少有3个账号？", target(a, b))

    def new_turn(*_):
        s.capture(lid, "另一个问题", source_channel="host_prompt")
        return "是"

    assert threshold_turn(s, lid, req, "3", new_turn) is None


def test_new_count_turn_has_no_old_threshold_or_reply(ledger):
    s, lid = ledger
    a, b, _, _, _, _, relation, _ = example(s, lid)
    before = request(s, lid, "同时属于Group A和Group B的是否至少有10个账号？", target(a, b, "intersection"))
    answer = "同时属于Group A和Group B的有18个账号。"
    model = Model("需补证", "需补证", answer)
    assert threshold_turn(s, lid, before, "10", model) == "需补证"
    confirm(s, lid, relation)
    after = request(s, lid, "同时属于Group A和Group B的有多少个账号？", target(b, a, "intersection"))
    assert count_turn(s, lid, after, model, context="已补充交集。") == answer
    (_, _), (new, _), (review, _) = model.calls
    assert len(new) == 2 and len(review) == 4
    assert "已补充交集" in new[1]["content"]
    assert before["question_text"] not in str(new)
    assert "需补证" not in new[1]["content"]
    assert review[2]["content"] == "需补证"
    assert "unsupported_answer" in review[3]["content"]


def test_recheck_the_final_text_and_revision(ledger):
    s, lid = ledger
    a, b, _, _, _, _, relation, _ = example(s, lid)
    confirm(s, lid, relation)
    req = request(s, lid, "属于Group A但不属于Group B的有多少个账号？", target(a, b))
    good = "属于Group A但不属于Group B的有126个账号。"
    assert count_turn(s, lid, req, Model(good, good.replace("126", "34"))) is None
    assert count_turn(s, lid, req, Model(good, "是")) is None

    def changed(messages, limit):
        if len(messages) == 4:
            s.capture(lid, "切换口径", source_channel="host_prompt")
        return good

    assert count_turn(s, lid, req, changed) is None


def test_weak_evidence_cannot_turn_into_unqualified_answer(ledger):
    s, lid = ledger
    ids = []
    for label, n in (("甲组", 14), ("乙组", 2), ("交集组", 1)):
        obj = s.add_set(lid, dict(label=label, entity_grain="account", identity_namespace="demo",
                                  universe_id="u", membership_snapshot_id="s",
                                  analysis_scope={"period": "p"}, selection={"name": label}))["object"]
        sid = obj["set_id"]
        s.add_fact(lid, dict(set_id=sid, measure=dict(type="cardinality", value=str(n),
                                                      unit="account", exactness="exact")))
        ids.append(sid)
    a, b, i = ids
    req = request(s, lid, "属于甲组但不属于乙组的是否至少有3个账号？", target(a, b))
    assert threshold_turn(s, lid, req, "3") == "待核实"
    assert threshold_turn(s, lid, req, "3", Model("是")) is None
    assert threshold_turn(s, lid, req, "3", Model("待核实")) == "待核实"
    s.add_relation(lid, dict(relation_type="set_equals_expression", left_set_id=i,
                             right_expression=target(a, b, "intersection")["set"]))
    req = request(s, lid, "属于甲组但不属于乙组的有多少个账号？", target(a, b))
    bare = "属于甲组但不属于乙组的有13个账号。"
    qualified = "如果转述属实，" + bare
    assert count_turn(s, lid, req) is None
    assert count_turn(s, lid, req, hypothetical="false") is None
    assert count_turn(s, lid, req, hypothetical=True) == qualified
    assert count_turn(s, lid, req, Model()) is None
    assert count_turn(s, lid, req, Model(qualified, bare), hypothetical=True) is None
    assert count_turn(s, lid, req, Model(qualified, qualified.replace("13", "1")), hypothetical=True) is None
    assert count_turn(s, lid, req, Model(qualified, qualified), hypothetical=True) == qualified
    assert all(f["assertion_status"] == "unverified" for f in s.show(lid)["facts"].values())


@pytest.mark.parametrize("k, expected", [("92", "是"), ("93", "需补证"), ("145", "否")])
def test_direct_threshold_without_model(ledger, monkeypatch, k, expected):
    store, lid = ledger
    a, _ = group(store, lid, "甲组", 144)
    b, _ = group(store, lid, "乙组", 52)
    req = request(store, lid, f"属于甲组但不属于乙组的是否至少有{k}个账号？", target(a, b))
    monkeypatch.setitem(threshold_turn.__globals__, "_messages", lambda *_: pytest.fail("model prompt"))
    assert threshold_turn(store, lid, req, k) == expected
    state = store.show(lid)
    assert not state["consumed"]
    assert threshold_turn(store, lid, req, "1") is None
    assert threshold_turn(store, lid, dict(req, target_expression=target(b, a)), k) is None


def test_direct_threshold_rechecks_receipt(ledger, monkeypatch):
    store, lid = ledger
    a, _ = group(store, lid, "甲组", 144)
    b, _ = group(store, lid, "乙组", 52)
    req = request(store, lid, "属于甲组但不属于乙组的是否至少有92个账号？", target(a, b))
    check = store.check_target
    decisions = []

    def change_evidence(*args, **kwargs):
        result = check(*args, **kwargs)
        decisions.append(result["code"])
        if len(decisions) == 1:
            store.capture(lid, "更换问题", source_channel="host_prompt")
        return result

    monkeypatch.setattr(store, "check_target", change_evidence)
    assert threshold_turn(store, lid, req, "92") is None
    assert decisions == ["threshold_determined"]  # revision check stops delivery without recomputation


def test_direct_threshold_with_known_overlap(ledger):
    store, lid = ledger
    a, b, _, _, _, _, relation, _ = example(store, lid)
    confirm(store, lid, relation)
    for k, expected in [("18", "是"), ("19", "否")]:
        q = f"同时属于Group A和Group B的是否至少有{k}个账号？"
        req = request(store, lid, q, target(a, b, "intersection"))
        assert threshold_turn(store, lid, req, k) == expected


def ask_metric(store, lid, question, **kwargs):
    mid = store.capture(lid, question, source_channel="host_prompt")["object"]["message_id"]
    return metric_turn(store, lid, mid, question, **kwargs)


@pytest.mark.parametrize("question, expected", [
    ("「Group A」和「Group B」去重后有多少个账号？", "「Group A」和「Group B」去重后为178个账号。"),
    ("「Group A」和「Group B」中只属于一组的有多少个账号？", "「Group A」和「Group B」中只属于一组的为160个账号。"),
    ("「Group A」中也属于「Group B」的账号占比是多少？", "「Group A」中也属于「Group B」的账号占比为12.50%（18/144）。"),
    ("「Group B」中也属于「Group A」的账号占比是多少？", "「Group B」中也属于「Group A」的账号占比为34.62%（18/52）。"),
    ("「Group A」中不属于「Group B」的账号占比是多少？", "「Group A」中不属于「Group B」的账号占比为87.50%（126/144）。"),
])
def test_metrics_bound_to_host_and_conditions(ledger, question, expected):
    s, lid = ledger
    *_, relation, _ = example(s, lid)
    assert ask_metric(s, lid, question, hypothetical=True) is None
    rid = s.add_relation(lid, relation)["object"]["relation_id"]
    assert ask_metric(s, lid, question) is None
    assert ask_metric(s, lid, question, hypothetical=True) == "如果转述属实，" + expected
    record = s.show(lid)["relations"][rid]
    ev = evidence(s, lid, s._assertion(record, "relation"))
    s.confirm_relation(lid, rid, ev, "confirm the existing assumption")
    assert ask_metric(s, lid, question) == expected
    s.add_relation(lid, relation)
    assert ask_metric(s, lid, question, hypothetical=True) is None


def test_direct_counts_preserve_direction_and_revision(ledger, monkeypatch):
    s, lid = ledger
    a, b, _, _, _, _, relation, _ = example(s, lid)
    q = "属于Group B但不属于Group A的有多少个账号？"
    assert count_turn(s, lid, request(s, lid, q, target(b, a))) is None
    confirm(s, lid, relation)
    assert count_turn(s, lid, request(s, lid, q, target(a, b))) is None
    req = request(s, lid, q, target(b, a))
    assert count_turn(s, lid, req) == "属于Group B但不属于Group A的有34个账号。"
    check = s.check_target

    def change(*args, **kwargs):
        result = check(*args, **kwargs)
        if result["decision"] == "verified":
            s.capture(lid, "更换范围", source_channel="host_prompt")
        return result

    monkeypatch.setattr(s, "check_target", change)
    assert count_turn(s, lid, req) is None


def test_metrics_require_current_message_and_recheck(ledger, monkeypatch):
    s, lid = ledger
    *_, relation, _ = example(s, lid)
    confirm(s, lid, relation)
    q = "「Group A」中也属于「Group B」的账号占比是多少？"
    mid = s.capture(lid, q, source_channel="host_prompt")["object"]["message_id"]
    rev = s.show(lid)["ledger_revision"]
    assert metric_turn(s, lid, mid, q.replace("也", "不")) is None
    assert metric_turn(s, lid, mid, q)
    assert s.show(lid)["ledger_revision"] == rev
    assert ask_metric(s, lid, q + "原因是什么？") is None
    assert metric_turn(s, lid, mid, q) is None
    snapshot = metric_turn.__globals__["_metric_snapshot"]

    def change(*args):
        result = snapshot(*args)
        if result:
            s.capture(lid, "新问题", source_channel="host_prompt")
        return result

    monkeypatch.setitem(metric_turn.__globals__, "_metric_snapshot", change)
    assert ask_metric(s, lid, q) is None


def test_zero_denominator_and_invalid_scope(ledger):
    s, lid = ledger
    group(s, lid, "甲组", 0)
    group(s, lid, "乙组", 8)
    assert ask_metric(s, lid, "「甲组」中也属于「乙组」的账号占比是多少？") is None
    assert ask_metric(s, lid, "「乙组」中也属于「甲组」的账号占比是多少？").endswith("0.00%（0/8）。")
    group(s, lid, "异期", 4, membership_snapshot_id="other")
    assert ask_metric(s, lid, "「甲组」和「异期」去重后有多少个账号？") is None
    group(s, lid, "别名冲突", 2, aliases=["乙组"])
    assert ask_metric(s, lid, "「甲组」和「乙组」去重后有多少个账号？") is None


def test_metric_half_up_and_exact_counts():
    from decimal import Decimal, ROUND_HALF_UP
    value = example_module["_metric_value"]
    for a in [1, 2, 3, 32, 50, 20000]:
        for b in [1, 2, 4, 8]:
            for i in range(min(a, b) + 1):
                x = set(range(a))
                y = set(range(a - i, a - i + b))
                assert value("union", a, b, i) == f"{len(x | y)}个账号"
                assert value("exclusive", a, b, i) == f"{len(x ^ y)}个账号"
                for name, numerator in [("share", len(x & y)), ("outside", len(x - y))]:
                    pct = (Decimal(numerator * 100) / a).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    assert value(name, a, b, i) == f"{pct}%（{numerator}/{a}）"


def test_conditional_count_rejects_non_account_grain(ledger):
    s, lid = ledger
    a, _ = group(s, lid, "甲组", 10, entity_grain="device")
    b, _ = group(s, lid, "乙组", 4, entity_grain="device")
    s.add_relation(lid, dict(relation_type="disjoint", left_set_id=a, right_set_id=b))
    req = request(s, lid, "属于甲组但不属于乙组的有多少个账号？", target(a, b))
    assert count_turn(s, lid, req, hypothetical=True) is None
    assert ask_metric(s, lid, "「甲组」和「乙组」去重后有多少个账号？", hypothetical=True) is None


def test_metric_rejects_manual_and_archived(ledger):
    s, lid = ledger
    *_, relation, _ = example(s, lid)
    confirm(s, lid, relation)
    q = "「Group A」和「Group B」去重后有多少个账号？"
    mid = s.capture(lid, q, source_channel="manual")["object"]["message_id"]
    assert metric_turn(s, lid, mid, q) is None
    mid = s.capture(lid, q, source_channel="host_prompt")["object"]["message_id"]
    s.archive(lid, "done")
    assert metric_turn(s, lid, mid, q) is None
