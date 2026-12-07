import os
from wbo.ingest import ingest_pending,ingest_source
from wbo.manifest import scan_sources
from wbo.source_registry import load_registry
from wbo.util import sha256_file
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace

def test_scan_skips_version_archive_and_uses_metadata_cache(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"materials"/"brief.md";source.write_text("same-size",encoding="utf-8")
    first=scan_sources(workspace)
    assert first["summary"]["new"]==1
    calls=0
    import wbo.manifest as manifest
    original=manifest.sha256_file
    def counted(path):
        nonlocal calls
        calls+=1
        return original(path)
    monkeypatch.setattr(manifest,"sha256_file",counted)
    second=scan_sources(workspace)
    assert second["summary"]["unchanged"]==1
    assert calls==0
    stat=source.stat()
    source.write_text("new-value",encoding="utf-8")
    os.utime(source,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    quick=scan_sources(workspace)
    assert quick["summary"]["unchanged"]==1
    deep=scan_sources(workspace,deep=True)
    assert deep["summary"]["modified"]==1

def test_pending_ingest_archives_then_clears_inbox(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"inbox"/"pending.md";source.write_text("pending source",encoding="utf-8")
    results=ingest_pending(workspace)
    assert len(results)==1 and results[0]["inbox_removed"] is True
    assert not source.exists()
    archived=workspace/results[0]["material_path"]
    assert archived.is_file() and sha256_file(archived)==results[0]["source_sha256"]
    manifest=scan_sources(workspace)
    assert not any(item["path"].startswith("materials/src-") for item in manifest["items"])
    assert manifest["summary"]["removed"]==0

def test_fast_validate_uses_stat_cache_but_deep_validate_checks_hash(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"inbox"/"source.md";source.write_text("immutable",encoding="utf-8")
    receipt=ingest_source(workspace,source)
    assert validate_workspace(workspace)["ok"]
    raw=workspace/receipt["raw_paths"][0]
    stat=raw.stat()
    raw.write_text("tampered!",encoding="utf-8")
    os.utime(raw,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    assert validate_workspace(workspace)["ok"]
    assert not validate_workspace(workspace,deep=True)["ok"]
