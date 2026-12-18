"""Synthetic current, historical and provenance regressions."""
import json
import pytest

from test_continuity import evidence, example, group, ledger
from wbo.cli import main
from wbo.continuity_schema import validate_relation
from wbo.continuity_store import LedgerStore
from wbo.ingest import ingest_source
from wbo.notes import create_note
from wbo.search import search_workspace


def metric(store, lid, sid, key, value, unit="account", kind="sum", exactness="exact"):
    obj = dict(set_id=sid, metric_id=key,
               measure=dict(type=kind, unit=unit, value=str(value), exactness=exactness))
    ev = evidence(store, lid, store._assertion(obj, "fact"))
    return store.add_fact(lid, dict(obj, evidence_refs=ev))["object"]["fact_id"]


def replace(store, lid, previous, replacement):
    assertion = {"assert": "supersede", "category": "fact", "old_id": previous, "replacement_id": replacement}
    store.supersede(lid, "fact", previous, replacement, evidence(store, lid, assertion), "correction")


def fingerprint(store, lid):
    paths = [store.root / "index.json", *store._directory(lid).glob("*.*")]
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}


def test_replay_budget_and_read_only_cli(ledger, capsys):
    store, lid = ledger
    sid, _ = group(store, lid, "Scope", 300)
    old = metric(store, lid, sid, "actual", 100)
    goal = metric(store, lid, sid, "goal", 200)
    rev = store.show(lid)["ledger_revision"]
    first = prev = old
    for i in range(101, 112):
        new = metric(store, lid, sid, "actual", i)
        replace(store, lid, prev, new)
        prev = new
    current = store.brief(lid)
    assert len(current) <= 3200 and new in current and old not in current
    assert (store._directory(lid) / "brief.md").read_text(encoding="utf8") == current
    request = {"set_id": sid, "op": "ratio_pct", "metrics": ["actual", "goal"]}
    before = fingerprint(store, lid)
    s = LedgerStore(store.workspace, read_only=True)
    assert len(s.history(lid)["revisions"]) == len(store._events(lid))
    audit = s.history(lid, revision=rev)
    assert audit["facts"][first]["measure"]["value"] == "100"
    assert new not in audit["facts"] and audit["facts"][first]["provenance_refs"]
    assert s.calculate(lid, request)["result"]["value"] == "55.50"
    assert s.calculate(lid, request, revision=rev)["used_fact_ids"] == [first, goal]
    assert s.calculate(lid, dict(request, expected_ledger_revision=rev))["code"] == "revision_mismatch"
    with pytest.raises(ValueError, match="Unknown ledger revision"):
        s.brief(lid, revision=rev[:10])
    with pytest.raises(ValueError, match="Unknown set"):
        s.brief(lid, set_id="absent")
    (store.workspace / "input.json").write_text(json.dumps(request), encoding="utf8")
    args = ["-w", str(store.workspace), "--session-id", "session", "--client", "test"]
    assert main(["continuity", "history", *args]) == 0
    assert rev in [r["event_sha256"] for r in json.loads(capsys.readouterr().out)["result"]["revisions"]]
    assert main(["continuity", "brief", *args, "--at-revision", rev, "--set-id", sid]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["ledger_revision"] == rev and old in body["result"]["brief"] and new not in body["result"]["brief"]
    assert main(["continuity", "calculate", "input.json", *args, "--at-revision", rev]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["result"]["value"] == "50.00"
    assert fingerprint(store, lid) == before
    store.archive(lid, "done")
    assert store.calculate(lid, request)["code"] == "archived"
    assert store.calculate(lid, request, revision=rev)["decision"] == "answer"


def test_replay_honors_removal_and_checks_later_events(ledger):
    store, lid = ledger
    sid, fid = group(store, lid, "Scope", 10)
    state = store.show(lid)
    rev = state["ledger_revision"]
    store.remove_message_content(lid, state["facts"][fid]["evidence_refs"][0]["message_id"])
    assert fid not in store.brief(lid, revision=rev)
    assert "measure" not in store.history(lid, revision=rev)["facts"][fid]
    assert "disputed" in store.brief(lid)
    path = store._directory(lid) / "events.jsonl"
    path.write_bytes(path.read_bytes().replace(b"message_content_removed", b"message_content_changed"))
    with pytest.raises(ValueError, match="integrity"):
        store.brief(lid, revision=rev)


def test_derived_dependencies_and_focus(ledger):
    store, lid = ledger
    a, b, i, fa, fb, fi, rel, req = example(store, lid)
    # Capture the canonical intersection regardless of random set ID order.
    rel = validate_relation(rel)
    store.add_relation(lid, dict(rel, evidence_refs=evidence(store, lid, store._assertion(rel, "relation"))))
    rev = store.show(lid)["ledger_revision"]
    assert '"value":"34"' in store.brief(lid)
    assert fi not in store.brief(lid, set_id=b)
    row = dict(set_id=b, measure=dict(type="cardinality", value="53", exactness="exact", unit="account"))
    new = store.add_fact(lid, dict(row, evidence_refs=evidence(store, lid, store._assertion(row, "fact"))))
    assert "derived:" not in store.brief(lid)
    replace(store, lid, fb, new["object"]["fact_id"])
    assert '"value":"35"' in store.brief(lid) and '"value":"34"' not in store.brief(lid)
    assert '"value":"34"' in store.brief(lid, revision=rev)


def test_calculation_refusals_and_precision(ledger):
    store, lid = ledger
    sid, _ = group(store, lid, "Scope", 20)
    for name, n in (("x", 3), ("y", 32), ("zero", 0), ("negative", -5)):
        metric(store, lid, sid, name, n)
    def calc(op, *keys):
        return store.calculate(lid, dict(set_id=sid, op=op, metrics=list(keys)))
    assert calc("ratio_pct", "x", "y")["result"]["value"] == "9.38"
    assert calc("change_pct", "x", "y")["result"]["value"] == "-90.63"
    assert calc("delta", "x", "y")["result"]["value"] == "-29"
    assert calc("rank", "x", "negative", "y")["result"]["descending"] == ["y", "x", "negative"]
    for key in ("zero", "negative"):
        assert calc("ratio_pct", "x", key)["code"] == "nonpositive_denominator"
    with pytest.raises(ValueError):
        calc("rank", "x", "x")
    metric(store, lid, sid, "money", 4, unit="USD")
    assert calc("delta", "x", "money")["code"] == "incompatible_measures"
    rounded = metric(store, lid, sid, "round", 10, exactness="rounded")
    stale = metric(store, lid, sid, "rate", 8, kind="rate")
    metric(store, lid, sid, "y", 9)
    brief = store.brief(lid)
    assert stale not in brief and rounded not in brief and "disputed" in brief
    rev = store.history(lid)["ledger_revision"]
    assert store.history(lid, revision=rev)["facts"][stale]["reported_only"]
    for key in ("y", "round", "missing", "rate"):
        assert calc("delta", "x", key)["decision"] == "block"


def test_old_source_cannot_support_current_metric(ledger):
    store, lid = ledger
    p = store.workspace / "inbox" / "sample.csv"
    p.write_text("account,tier\na,X\nb,X\n", encoding="utf8")
    receipt = ingest_source(store.workspace, p)
    sid, _ = group(store, lid, "Tier", 2, selection={"filters": {"tier": "X"}})
    ref = dict(kind="table_cardinality", column="account", filters={"tier": "X"},
               source=dict(source_id=receipt["source_id"], version=receipt["source_sha256"]))
    result = store.add_fact(lid, dict(set_id=sid, metric_id="sourcecount", evidence_refs=[ref],
                            measure=dict(type="cardinality", unit="account", value="2", exactness="exact")))
    rev = result["state"]["ledger_revision"]
    assert "sourcecount" in store.brief(lid)
    p.write_text("account,tier\na,X\nb,Y\n", encoding="utf8")
    ingest_source(store.workspace, p)
    assert "sourcecount" not in store.brief(lid)
    assert "sourcecount" in store.brief(lid, revision=rev)


def test_search_current_and_history(ledger):
    store, _ = ledger
    ws = store.workspace
    path = ws / "inbox" / "sample.md"
    path.write_text("example_metric 10", encoding="utf8")
    first = ingest_source(ws, path)
    note = create_note(ws, "Example_metric", "source-summary", first["material_path"])
    path.write_text("example_metric 11", encoding="utf8")
    ingest_source(ws, path)
    assert note["path"] not in {hit["path"] for hit in search_workspace(ws, "example_metric")}
    assert note["path"] in {hit["path"] for hit in search_workspace(ws, "example_metric", view="history")}
    assert [hit["source_review_status"] for hit in search_workspace(
        ws, "example_metric", scope="raw", view="current")] == ["current"]
    pin = dict(scope="raw", view="history", source_id=first["source_id"], version=first["source_sha256"])
    hits = search_workspace(ws, "example_metric", **pin)
    assert len(hits) == 1 and hits[0]["source_review_status"] == "superseded"
    with pytest.raises(ValueError):
        search_workspace(ws, "example_metric", **dict(pin, version="wrong"))
    (ws / first["raw_paths"][0]).write_text("modified", encoding="utf8")
    with pytest.raises(ValueError, match="hash mismatch"):
        search_workspace(ws, "example_metric", **pin)


def test_unknown_and_unconfirmed_scopes_do_not_support_a_result(ledger):
    store, lid = ledger
    sid, _ = group(store, lid, "Pending", 10, membership_snapshot_id=None)
    metric(store, lid, sid, "first", 1)
    metric(store, lid, sid, "second", 2)
    request = dict(set_id=sid, op="ratio_pct", metrics=["first", "second"])
    assert store.calculate(lid, request)["code"] == "ineligible_scope"
    unverified = store.add_fact(lid, dict(set_id=sid, metric_id="hypothesis",
                                measure=dict(type="sum", unit="account", value="125", exactness="exact")))
    brief = store.brief(lid)
    assert "hypothesis" not in brief and "unverified_or_inexact" in brief
    assert unverified["object"]["fact_id"] not in brief
    assert "125" not in [json.loads(row[7:])["measure"]["value"] for row in brief.splitlines()
                         if row.startswith("facts: ")]


def test_oversize_scope_does_not_emit_orphan_values(ledger):
    store, lid = ledger
    _, fid = group(store, lid, "Large", 1999, analysis_scope={"description": "x" * 4000})
    _, other = group(store, lid, "Small", 11)
    brief = store.brief(lid)
    assert fid not in brief and other in brief and len(brief) <= 3200


def test_direct_lookup_binds_scope_and_revision(ledger):
    store, lid = ledger
    selection = {"name": "scope", "filters": {"tier": "paid"}}
    sid, _ = group(store, lid, "Scope", 10, selection=selection)
    fid = metric(store, lid, sid, "revenue", "12345.678901234567891", unit="USD")
    other = metric(store, lid, sid, "goal", 20, unit="USD")
    rev = store.history(lid)["ledger_revision"]
    req = dict(op="lookup", metrics=["revenue"], set_id=sid, expected_ledger_revision=rev)
    with pytest.raises(ValueError):
        store.calculate(lid, req)
    req["selection"] = selection
    found = store.calculate(lid, req)
    assert found["result"]["value"] == "12345.678901234567891"
    assert found["result"]["unit"] == "USD"
    assert found["used_fact_ids"] == [fid] and other not in found["used_fact_ids"]
    for wrong in ({"name": "scope"}, dict(selection, platform="android"), {"filters": {"tier": "free"}}):
        refused = store.calculate(lid, dict(req, selection=wrong))
        assert refused["code"] == "selection_mismatch" and "result" not in refused
        refused = store.calculate(lid, dict(req, op="ratio_pct", metrics=["revenue", "goal"], selection=wrong))
        assert refused["code"] == "selection_mismatch"
    store.capture(lid, "later turn")
    assert store.calculate(lid, req)["code"] == "revision_mismatch"
    assert store.calculate(lid, req, revision=rev)["result"] == found["result"]
