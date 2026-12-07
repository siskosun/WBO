from wbo.workspace import init_workspace
from wbo.ingest import ingest_source

def test_plain_text_ingest_stages_original_and_is_idempotent(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.md";source.write_text("# Source\nA stable method.",encoding="utf-8")
    first=ingest_source(workspace,source)
    second=ingest_source(workspace,source)
    assert first["status"]=="copied"
    assert second["status"]=="unchanged"
    assert (workspace/first["raw_paths"][0]).read_text(encoding="utf-8")==source.read_text(encoding="utf-8")
    assert (workspace/first["material_path"]).read_text(encoding="utf-8")==source.read_text(encoding="utf-8")
    assert first["manifest_summary"]["new"]==0

def test_same_filename_different_sources_do_not_overwrite(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    first=tmp_path/"a"/"brief.md";first.parent.mkdir();first.write_text("first",encoding="utf-8")
    second=tmp_path/"b"/"brief.md";second.parent.mkdir();second.write_text("second",encoding="utf-8")
    one=ingest_source(workspace,first);two=ingest_source(workspace,second)
    assert one["material_path"]!=two["material_path"]
    assert one["raw_paths"][0]!=two["raw_paths"][0]
    assert (workspace/one["material_path"]).read_text(encoding="utf-8")=="first"
    assert (workspace/two["material_path"]).read_text(encoding="utf-8")=="second"

def test_workspace_relative_path_precedes_current_directory(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"materials"/"source.md";source.write_text("workspace source",encoding="utf-8")
    outside=tmp_path/"elsewhere";outside.mkdir()
    monkeypatch.chdir(outside)
    result=ingest_source(workspace,"materials/source.md")
    assert (workspace/result["material_path"]).read_text(encoding="utf-8")=="workspace source"

def test_reject_unsupported_file(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.exe";source.write_text("no",encoding="utf-8")
    try:ingest_source(workspace,source)
    except ValueError as exc:assert "Unsupported" in str(exc)
    else:raise AssertionError("Unsupported extension must fail")
