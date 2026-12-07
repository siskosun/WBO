import builtins
import sys
import pytest
from wbo.ingest import ingest_source
from wbo.notes import create_note
from wbo.review import list_reviews,resolve_review,read_note
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace
from wbo.search import search_workspace

def test_version_change_queues_review_and_preserves_historical_claims(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    original=workspace/"inbox"/"metric.md";original.write_text("unique_metric 10",encoding="utf-8")
    first=ingest_source(workspace,original)
    note=create_note(workspace,"Metric","concept",first["material_path"])
    assert list_reviews(workspace)["summary"]["pending_review"]==0
    original.write_text("unique_metric 20",encoding="utf-8")
    second=ingest_source(workspace,original)
    assert list_reviews(workspace)["pending_review"][0]["note"]==note["path"]
    assert next(x for x in search_workspace(workspace,"Metric",scope="wiki") if x["path"]==note["path"])["source_review_status"]=="pending"
    monkeypatch.setattr(sys.stdin,"isatty",lambda:False)
    with pytest.raises(ValueError,match="interactive"):resolve_review(workspace,note["path"],first["source_id"],"historical","agent")
    monkeypatch.setattr(sys.stdin,"isatty",lambda:True)
    monkeypatch.setattr(builtins,"input",lambda _:f"REVIEW {first['source_id'][-8:]} historical")
    resolve_review(workspace,note["path"],first["source_id"],"historical","human")
    assert list_reviews(workspace)["summary"]["pending_review"]==0
    assert list_reviews(workspace)["summary"]["historical"]==1
    data,_=read_note(workspace/note["path"])
    assert data["sources"][0]["version"]==first["source_sha256"]
    assert validate_workspace(workspace)["ok"]
    original.write_text("unique_metric 30",encoding="utf-8")
    ingest_source(workspace,original)
    assert list_reviews(workspace)["summary"]["pending_review"]==1
    (workspace/first["raw_paths"][0]).write_text("tampered",encoding="utf-8")
    assert not validate_workspace(workspace)["ok"]

def test_revised_review_retains_prior_reference(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    original=workspace/"inbox"/"source.md";original.write_text("v1",encoding="utf-8")
    first=ingest_source(workspace,original)
    note=create_note(workspace,"Claim","concept",first["material_path"])
    original.write_text("v2",encoding="utf-8")
    second=ingest_source(workspace,original)
    monkeypatch.setattr(sys.stdin,"isatty",lambda:True)
    monkeypatch.setattr(builtins,"input",lambda _:f"REVIEW {first['source_id'][-8:]} revised")
    resolve_review(workspace,note["path"],first["source_id"],"revised","human")
    data,_=read_note(workspace/note["path"])
    assert data["sources"][0]["version"]==second["source_sha256"]
    assert data["source_reviews"][0]["previous_reference"]["version"]==first["source_sha256"]
    assert list_reviews(workspace)["summary"]["pending_review"]==0
