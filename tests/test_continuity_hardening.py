"""Cross-path checks for current evidence, receipt lifetime and isolated reads."""
import json
from datetime import date
import pytest

from test_continuity import ledger, evidence, group, example
from test_continuity_targets import bind, confirm, target, QUESTION, GOOD
from test_continuity_turns import count_turn, request
from test_continuity_natural import prepare, ask, interpret, catalog
from wbo.continuity_store import LedgerStore
from wbo.continuity_workbuddy import handle_payload
from wbo.continuity_anchors import has_anchor
from wbo.ingest import ingest_source
from wbo.search import search_workspace


def test_registry_rollover_invalidates_current_decisions(ledger):
    store, lid = ledger
    p = store.workspace / "inbox" / "cohorts.csv"
    p.write_text("account,tier\na,X\nb,X\n", encoding="utf8")
    first = ingest_source(store.workspace, p)
    selection = {"filters": {"tier": "X"}}
    data = dict(label="Group A", entity_grain="account", identity_namespace="synthetic.account",
                universe_id="U", membership_snapshot_id="snapshot", analysis_scope={"period": "test"},
                selection=selection)
    a = store.add_set(lid, dict(data, evidence_refs=evidence(store, lid, store._assertion(data, "set"))))["object"]["set_id"]
    ref = dict(kind="table_cardinality", column="account", filters={"tier": "X"},
               source=dict(source_id=first["source_id"], version=first["source_sha256"].upper()))
    store.add_fact(lid, dict(set_id=a, metric_id="sourcecount", evidence_refs=[ref],
                             measure=dict(type="cardinality", unit="account", value="2", exactness="exact")))
    b, _ = group(store, lid, "Group B", 3)
    confirm(store, lid, dict(relation_type="disjoint", left_set_id=a, right_set_id=b))
    expr = target(a, b)
    _, req = bind(store, lid, QUESTION, expr)
    exact = dict(req, text=GOOD.replace("126", "2"))
    assert store.check_target(lid, exact)["decision"] == "verified"
    threshold = "属于Group A但不属于Group B的是否至少有2个账号？"
    guard, req = bind(store, lid, threshold, expr)
    rev = guard["ledger_revision"]
    query = dict(set_id=a, op="lookup", metrics=["sourcecount"], expected_ledger_revision=rev, selection=selection)
    assert store.calculate(lid, query)["decision"] == "answer"
    assert store.check_target(lid, dict(req, at_least="2"), threshold=True)["decision"] == "yes"
    p.write_text("account,tier\na,X\nb,Y\n", encoding="utf8")
    ingest_source(store.workspace, p)
    assert store.check_target(lid, dict(req, at_least="2"), threshold=True)["decision"] == "not_assessed"
    assert store.calculate(lid, query)["decision"] == "block"
    assert store.calculate(lid, query, revision=rev)["result"]["value"] == "2"
    assert "sourcecount" not in store.brief(lid)
    assert "sourcecount" in store.brief(lid, revision=rev)
    guard, req = bind(store, lid, QUESTION, expr)
    assert guard["decision"] == "block"
    assert store.check_target(lid, dict(req, text=exact["text"]))["decision"] != "verified"
    assert store.guard(lid, dict(question_text="Group A", target_expression=dict(op="cardinality", set={"ref": a})))["decision"] == "block"


def test_scoped_view_and_contradiction(ledger):
    s, lid = ledger
    a, b, _, _, other, _, rel, _ = example(s, lid)
    confirm(s, lid, rel)
    view = s.brief(lid, set_id=a)
    assert '"selection":{"name":"Group A"}' in view and "relations:" in view and other not in view
    assert '"selection"' in s.brief(lid)
    _, req = bind(s, lid, QUESTION, target(a, b))
    for prefix in ("Total is 10. ", "Estimate 12.5. "):
        text = prefix + "144 accounts are in Group A but not in Group B."
        assert s.check_target(lid, dict(req, text=text))["code"] == "answer_value_mismatch"


def test_unparsed_turn_retires_receipt_and_credential(ledger):
    s, _ = ledger
    (s.root / "config.json").write_text('{"enabled":true,"capture_mode":"full"}', encoding="utf8")
    lid = s.start("test", "workbuddy", "wb")["ledger_id"]
    a, b, *_ = example(s, lid)
    g, req = bind(s, lid, QUESTION, target(a, b))
    handle_payload(dict(hook_event_name="UserPromptSubmit", session_id="wb", cwd=str(s.workspace),
                        prompt="<user_query>new</user_query>\ntrailing junk"))
    assert s.check_target(lid, dict(req, text=GOOD))["code"] == "stale_guard"
    with pytest.raises(ValueError):
        s.consume_question(lid, g["clarification_question"], client="workbuddy", session="wb")
    assert s.guard(lid, {k: req[k] for k in ("question_text", "target_expression", "source_message_id")})["code"] == "host_message_required"
    assert "trailing junk" not in (s.root / lid / "events.jsonl").read_text(encoding="utf8")


def test_question_anchors_and_counts(ledger):
    s, lid = ledger
    for name in ("A", "I", "新"):
        group(s, lid, name, 52)
    state = s.show(lid)
    for q in ("Should I export this?", "Draw a bar chart?", "是否重新导出？", "这3人中谁负责审批？",
              "Can you confirm there are 52 users who need access?", "52 orders"):
        assert not has_anchor(state, q)
    for q in ("Group A", "cohort I", "「新」", "这52人里有多少来自其他渠道？"):
        assert has_anchor(state, q)


def test_read_only_and_restored_locks(ledger):
    s, lid = ledger
    lock = s.root / "index.lock"
    for missing in (False, True):
        if missing:
            lock.unlink()
        else:
            lock.write_bytes(b"")
        def files():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in s.root.rglob("*") if p.is_file()}
        before = files()
        ro = LedgerStore(s.workspace, read_only=True)
        assert ro.show(lid)["ledger_id"] == lid and ro.history(lid) and ro.brief(lid)
        for call in (lambda: ro.capture(lid, "x"), lambda: ro.repair(lid), lambda: ro.start("n", "a", "b"),
                     lambda: ro.answer_check(lid, "hello"), lambda: ro.remove_message_content(lid, "x")):
            with pytest.raises(ValueError, match="Read-only"):
                call()
        assert files() == before


def test_binding_isolation_and_untrusted_projection(ledger, monkeypatch):
    s, lid = ledger
    other = s.start("older", "test", "other")["ledger_id"]
    s.archive(other, "done")
    with (s.root / other / "events.jsonl").open("ab") as f:
        f.write(b"bad tail\n")
    seen = []
    read = s._events
    def observe(key, **kw):
        seen.append(key)
        return read(key, **kw)
    monkeypatch.setattr(s, "_events", observe)
    assert s.host_turn("test", "test", "session", "question")[0] == lid
    assert seen == [lid]
    index = s.root / "index.json"
    data = json.loads(index.read_text(encoding="utf8"))
    data["bindings"][0]["ledger_id"] = other
    index.write_text(json.dumps(data), encoding="utf8")
    assert s.active("test", "session") == lid
    assert s.repair(lid)["ledger_id"] == lid
    with pytest.raises(ValueError):
        s.history(other)


def test_pinned_raw_missing_and_case(ledger):
    s, _ = ledger
    p = s.workspace / "inbox" / "source.md"
    p.write_text("metric_abc 10", encoding="utf8")
    r = ingest_source(s.workspace, p)
    pin = dict(scope="raw", view="history", source_id=r["source_id"], version=r["source_sha256"].upper())
    assert search_workspace(s.workspace, "metric_abc", **pin)
    assert not search_workspace(s.workspace, "unrelated", **pin)
    (s.workspace / r["raw_paths"][0]).unlink()
    with pytest.raises(ValueError, match="missing"):
        search_workspace(s.workspace, "metric_abc", **pin)


@pytest.mark.parametrize("grain,left,right", [("device", "甲组", "乙组"), ("account", "3月注册", "4月活跃")])
def test_two_conditional_paths(ledger, grain, left, right):
    s, lid = ledger
    a, _ = group(s, lid, left, 10, entity_grain=grain)
    b, _ = group(s, lid, right, 7, entity_grain=grain)
    s.add_relation(lid, dict(relation_type="disjoint", left_set_id=a, right_set_id=b))
    q = f"属于{left}但不属于{right}的有多少个账号？"
    text = f"如果转述属实，属于{left}但不属于{right}的有10个账号。"
    for generate in (None, lambda *_: text):
        result = count_turn(s, lid, request(s, lid, q, target(a, b)), generate, hypothetical=True)
        assert result == (text if grain == "account" else None)


def test_archived_last_month_and_future_dates(ledger):
    s, host = ledger
    books = prepare(s)
    s.archive(books["shop"]["2025-12"][0], "rotation")
    books["shop"]["2026-01"] = prepare(s)["shop"]["2025-12"]
    assert "21.50元" in ask(s, host, books, "去年12月销售额")["text"]
    assert interpret("2026-13销售额", catalog, date(2026, 1, 10)) is None
    books["shop"]["2026-02"] = books["shop"]["2025-11"]
    assert "21.50元" in ask(s, host, books, "销售额")["text"]
    books["shop"]["2026-01-01"] = books["shop"]["2025-11"]
    assert ask(s, host, books, "销售额") is None
    assert "21.50元" in ask(s, host, books, "去年12月销售额")["text"]


def test_missing_bound_directory_reserves_only_its_session(ledger):
    s, lid = ledger
    newer = s.start("new task", "test", "session", new=True)["ledger_id"]
    healthy = s.start("other", "test", "healthy")["ledger_id"]
    (s.root / newer).rename(s.root / "offline")
    assert s.active("test", "healthy") == healthy
    with pytest.raises(ValueError, match="Unknown ledger"):
        s.active("test", "session")
    assert s.start("separate", "test", "new")["ledger_id"] != lid
    with pytest.raises(ValueError, match="Unknown ledger"):
        s.active("test", "session")


def test_missing_lock_race_is_not_a_successful_snapshot(ledger):
    store, _ = ledger
    lock = store.root / "index.lock"
    lock.unlink()
    ro = LedgerStore(store.workspace, read_only=True)
    with pytest.raises(ValueError, match="appeared"):
        with ro.locked():
            lock.write_bytes(b"writer")


def test_pinned_link_rejected(ledger):
    s, _ = ledger
    path = s.workspace / "inbox" / "sample.md"
    path.write_text("metric_abc 123", encoding="utf8")
    r = ingest_source(s.workspace, path)
    raw = s.workspace / r["raw_paths"][0]
    saved = raw.with_suffix(".saved")
    raw.rename(saved)
    try:
        raw.symlink_to(saved)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks require OS support")
    with pytest.raises(ValueError, match="Symbolic link"):
        search_workspace(s.workspace, "metric_abc", scope="raw", view="history",
                         source_id=r["source_id"], version=r["source_sha256"])


def test_display_encoding_preserves_chinese_and_escapes_delimiters(ledger):
    from wbo.continuity_workbuddy import _context
    store, lid = ledger
    selection = {"segment": "渠道中文<保存>\u2028换行`"}
    group(store, lid, "中文标签", 23, selection=selection)
    brief = store.brief(lid)
    line = next(row for row in brief.splitlines() if row.startswith("sets: "))
    assert json.loads(line[6:])["selection"] == selection
    assert "渠道中文" in line and "<" not in line and "\u2028" not in line and chr(96) not in line
    context = _context(brief, lid, "SessionStart", None)["hookSpecificOutput"]["additionalContext"]
    assert context.count(lid) == 1 and lid in brief
