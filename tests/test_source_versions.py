import pytest

from wbo.ingest import ingest_source
from wbo.source_registry import load_registry,find_source,verify_version
from wbo.workspace import init_workspace

def test_preserve_original_and_raw_versions(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"inbox"/"metric.md";source.write_text("metric 10",encoding="utf-8")
    first=ingest_source(workspace,source)
    source.write_text("metric 20",encoding="utf-8")
    second=ingest_source(workspace,source)
    assert first["source_id"]==second["source_id"]
    assert first["source_sha256"]!=second["source_sha256"]
    assert (workspace/first["material_path"]).read_text(encoding="utf-8")=="metric 10"
    assert (workspace/first["raw_paths"][0]).read_text(encoding="utf-8")=="metric 10"
    ingest_source(workspace,workspace/first["material_path"])
    record=find_source(load_registry(workspace),first["source_id"])
    assert record["latest_version"]==second["source_sha256"]
    assert all(not verify_version(workspace,v) for v in record["versions"])
    (workspace/first["raw_paths"][0]).write_text("tampered",encoding="utf-8")
    with pytest.raises(ValueError,match="hash mismatch"):
        ingest_source(workspace,workspace/first["material_path"])

def test_force_preserves_extraction_history(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"source.md";source.write_text("v1",encoding="utf-8")
    first=ingest_source(workspace,source)
    second=ingest_source(workspace,source,force=True)
    assert first["raw_paths"]!=second["raw_paths"]
    assert (workspace/first["raw_paths"][0]).read_text(encoding="utf-8")=="v1"
    source.write_text("older document",encoding="utf-8")
    third=ingest_source(workspace,source,historical=True)
    assert third["latest_version"]==first["source_sha256"]
    record=find_source(load_registry(workspace),first["source_id"])
    assert len(record["versions"])==2
    assert len(record["versions"][0]["extractions"])==2

def test_csv_extraction_isolated_and_versioned(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"data.csv";source.write_text("name,value\nA,10\n",encoding="utf-8")
    first=ingest_source(workspace,source)
    source.write_text("name,value\nA,20\n",encoding="utf-8")
    second=ingest_source(workspace,source)
    assert first["source_id"]==second["source_id"]
    assert first["raw_paths"]!=second["raw_paths"]
    assert "10" in (workspace/first["raw_paths"][0]).read_text(encoding="utf-8")
    assert "20" in (workspace/second["raw_paths"][0]).read_text(encoding="utf-8")

def test_explicit_version_of_links_renamed_source_and_triggers_review(tmp_path):
    from wbo.notes import create_note
    from wbo.review import list_reviews
    workspace=tmp_path/"workspace";init_workspace(workspace)
    original=workspace/"inbox"/"plan-v1.md";original.write_text("Plan v1",encoding="utf-8")
    first=ingest_source(workspace,original)
    note=create_note(workspace,"Plan summary","source-summary",first["material_path"])
    renamed=workspace/"inbox"/"plan-v2-renamed.md";renamed.write_text("Plan v2",encoding="utf-8")
    second=ingest_source(workspace,renamed,version_of=first["source_id"])
    assert second["source_id"]==first["source_id"]
    assert second["source_sha256"]!=first["source_sha256"]
    assert list_reviews(workspace)["summary"]["pending_review"]==1
    assert list_reviews(workspace)["pending_review"][0]["note"]==note["path"]

def test_same_filename_warns_without_auto_merging(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    a=tmp_path/"a"/"plan.md";a.parent.mkdir();a.write_text("Plan A",encoding="utf-8")
    b=tmp_path/"b"/"plan.md";b.parent.mkdir();b.write_text("Plan B",encoding="utf-8")
    first=ingest_source(workspace,a);second=ingest_source(workspace,b)
    assert first["source_id"]!=second["source_id"]
    assert any("same_filename" in x["match_reasons"] for x in second["possible_matches"])

def test_similar_text_candidates_are_suggested_but_not_merged(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    a=tmp_path/"plan-a.md";a.write_text("# Campaign plan\n\nThe team will launch a spring campaign for existing users. The budget is 100 units and the review date is May 20.\n",encoding="utf-8")
    b=tmp_path/"renamed-plan-b.md";b.write_text("# Campaign plan\n\nThe team will launch a spring campaign for existing users. The budget is 110 units and the review date is May 20.\n",encoding="utf-8")
    first=ingest_source(workspace,a);second=ingest_source(workspace,b)
    assert first["source_id"]!=second["source_id"]
    assert any("similar_text_90pct" in item["match_reasons"] for item in second["possible_matches"])
