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


def test_full_extraction_pointer_is_not_replaced_by_later_sample(tmp_path):
    import json
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.md";source.write_text("complete source",encoding="utf-8")
    full=ingest_source(workspace,source)
    full_raw=full["raw_paths"][0]
    sample=ingest_source(workspace,source,force=True,max_rows=1)
    registry=json.loads((workspace/"manifests/source-registry.json").read_text(encoding="utf-8"))
    version=registry["sources"][0]["versions"][0]
    assert version["raw_path"]==full_raw
    assert sample["raw_paths"][0]!=full_raw


def test_ingest_records_extraction_failure(tmp_path,monkeypatch):
    import json
    import pytest
    import wbo.ingest as ingest
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.md";source.write_text("source",encoding="utf-8")
    def fail(*args,**kwargs):
        raise RuntimeError("deliberate extraction failure")
    monkeypatch.setattr(ingest,"_extract",fail)
    with pytest.raises(RuntimeError,match="deliberate"):
        ingest.ingest_source(workspace,source,force=True)
    history=(workspace/"manifests/ingest-history.jsonl").read_text(encoding="utf-8").splitlines()
    event=json.loads(history[-1])
    assert event["status"]=="failed"
    assert event["stage"]=="extraction"
    assert "deliberate" in event["error"]


def test_ingest_receipt_includes_extraction_stats(tmp_path):
    import json
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.md";source.write_text("source text",encoding="utf-8")
    receipt=ingest_source(workspace,source)
    assert receipt["extraction_stats"]["file_count"]==1
    assert receipt["extraction_stats"]["primary_chars"]==11
    assert receipt["extraction_stats"]["duration_ms"]>=0

def test_kc_pin_change_invalidates_cached_extraction_and_moves_pointer(tmp_path,monkeypatch):
    import json
    import wbo.ingest as ingest
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"table.csv";source.write_text("name,value\nalpha,1\n",encoding="utf-8")
    calls=[]
    def fake_extract(workspace,material,display_name,source_id,digest,suffix,max_rows,timeout):
        index=len(calls);calls.append(index)
        target=workspace/"raw"/source_id/digest/("fake-"+str(index))
        target.mkdir(parents=True)
        primary=target/"table.md";primary.write_text("snapshot "+str(index),encoding="utf-8")
        relative=primary.relative_to(workspace).as_posix()
        return {"extractor":ingest._extractor_id(suffix),"extraction_id":"fake-"+str(index),
                "options":{"max_rows":max_rows},"raw_path":relative,
                "raw_sha256":{relative:ingest.sha256_file(primary)},"extracted_at":"2026-12-08T00:00:00+00:00",
                "stats":{"duration_ms":0,"file_count":1,"primary_chars":10,"empty_warning":False}}
    monkeypatch.setattr(ingest,"_extract",fake_extract)
    first=ingest.ingest_source(workspace,source)
    first_path=first["raw_paths"][0]
    monkeypatch.setattr(ingest,"KC_PIN","f"*40)
    ingest.ingest_source(workspace,source)
    registry=json.loads((workspace/"manifests/source-registry.json").read_text(encoding="utf-8"))
    version=registry["sources"][0]["versions"][0]
    assert len(calls)==2
    assert version["raw_path"]!=first_path
    assert version["raw_path"] in version["raw_sha256"]
    assert version["extractions"][-1]["extractor"]=="kc-ffffffffffff"


def test_long_windows_archive_path_blocks_publish_and_allows_retry(tmp_path, monkeypatch):
    import json

    import pytest

    import wbo.ingest as ingest
    from wbo.source_registry import load_registry

    workspace = tmp_path / "ws"
    init_workspace(workspace)
    source = tmp_path / "notes.md"
    source.write_text("source text", encoding="utf-8")
    # Set a limit just below the generated raw filename and above the original.
    raw_path = workspace / "raw" / ("src-" + "0" * 32) / "versions" / ("0" * 64) / "verbatim-v1-000000000000" / "source.md"
    limit = len(str(raw_path).encode("utf-16-le")) // 2
    monkeypatch.setattr(ingest, "WINDOWS_MAX_PATH", limit)
    monkeypatch.setattr(ingest, "_windows_long_paths_disabled", lambda: True)

    with pytest.raises(ValueError, match="Windows path limit.*source.md.*shorter WBO workspace path"):
        ingest_source(workspace, source)
    assert load_registry(workspace)["sources"] == []
    assert list((workspace / "raw").rglob("source.md")) == []
    assert list((workspace / ".wbo").glob("extract-*")) == []
    original, = (workspace / "materials").rglob("original.md")
    assert original.read_bytes() == source.read_bytes()
    history = workspace / "manifests/ingest-history.jsonl"
    assert json.loads(history.read_text(encoding="utf-8").splitlines()[-1])["status"] == "failed"

    monkeypatch.setattr(ingest, "_windows_long_paths_disabled", lambda: False)
    assert ingest_source(workspace, source)["status"] == "copied"
    assert ingest_source(workspace, source)["status"] == "unchanged"


def test_ingest_explains_windows_path_error_from_filesystem(tmp_path, monkeypatch):
    import pytest

    import wbo.ingest as ingest

    workspace = tmp_path / "ws"
    init_workspace(workspace)
    source = tmp_path / "notes.md"
    source.write_text("source text", encoding="utf-8")

    def fail(*_args, **_kwargs):
        error = OSError("archive file name is too long")
        error.winerror = 206
        raise error

    monkeypatch.setattr(ingest, "_extract", fail)
    with pytest.raises(ValueError, match="Windows path limit.*shorter WBO workspace path"):
        ingest_source(workspace, source)
