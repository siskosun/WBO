"""Regression checks for the default agent path, independent of the optional examples."""
import json

from test_continuity import group, ledger
from test_continuity_views import metric
from wbo import continuity_store
from wbo.continuity_anchors import has_anchor
from wbo.continuity_schema import raw_digest
from wbo.continuity_workbuddy import handle_payload


def test_one_projection_per_host_prompt(ledger, monkeypatch):
    store, lid = ledger
    group(store, lid, "Existing", 20)
    project = continuity_store.derived_projection
    revisions = []

    def observe(state):
        revisions.append(state["ledger_revision"])
        return project(state)

    monkeypatch.setattr(continuity_store, "derived_projection", observe)
    prompt = "Private prompt with no new published fact"
    active, receipt, brief = store.host_turn("same task", "test", "session", prompt)
    assert active == lid and receipt["content_sha256"] == raw_digest(prompt)
    assert receipt["capture_mode"] == "hash_only" and prompt not in brief
    assert len(revisions) == 1 and revisions[0] in brief and "Existing" in brief
    saved = json.loads((store._directory(lid) / "state.json").read_text(encoding="utf8"))
    assert saved["ledger_revision"] == revisions[0]
    assert saved["messages"][receipt["message_id"]] == receipt


def test_expanding_summary_preserves_visible_dependencies(ledger):
    store, lid = ledger
    sid, first = group(store, lid, "Reporting", 50)
    ids = [metric(store, lid, sid, f"metric_{i}", 100 + i) for i in range(16)]
    brief = store.brief(lid)
    assert 3200 < len(brief) <= 12000
    assert all(key in brief for key in [sid, first, *ids])


def test_alias_boundaries_and_no_size_inference(ledger):
    store, lid = ledger
    c, _ = group(store, lid, "C", 18)
    b, _ = group(store, lid, "Blue", 42)
    state = store.show(lid)
    assert not has_anchor(state, "At least 18 accounts on 2026-12-18 for $42?")
    assert has_anchor(state, "What about C?")
    req = {"target_expression": {"op": "cardinality", "set": {"ref": b}}}
    result = store.guard(lid, dict(req, question_text="Does Blue have at least 18 accounts?"))
    assert result["decision"] == "answer" and result["result"]["value"] == "42"
    result = store.guard(lid, dict(req, question_text="What about the 18-person group?"))
    assert result["code"] == "name_the_cohort" and result["candidate_set_ids"] == []
    result = store.guard(lid, dict(req, question_text="Blue, C or Green?"))
    assert result["candidate_set_ids"] == [c]
    group(store, lid, "Green", 18)
    assert store.guard(lid, dict(req, question_text="Blue, C or Green?"))["decision"] == "ambiguous_mapping"


def test_workbuddy_stop_does_not_police_free_prose(ledger):
    store, _ = ledger
    (store.root / "config.json").write_text('{"enabled":true,"display_guard":true,"capture_mode":"full"}', encoding="utf8")
    lid = store.start("example", "workbuddy", "test")["ledger_id"]
    group(store, lid, "Blue", 42)
    checks = store._directory(lid) / "checks.jsonl"
    before = checks.read_bytes() if checks.exists() else None
    payload = {"hook_event_name": "Stop", "session_id": "test", "last_assistant_message": "Blue cost $25."}
    assert handle_payload(payload, store.workspace) == {"continue": True}
    assert (checks.read_bytes() if checks.exists() else None) == before
