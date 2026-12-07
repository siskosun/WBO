from pathlib import Path
from wbo.workspace import init_workspace
from wbo.manifest import scan_sources
from wbo.search import search_workspace
from wbo.validate import validate_workspace

def test_init_is_additive_and_installs_skills_and_examples(tmp_path):
    root=tmp_path/"workspace"
    result=init_workspace(root)
    assert (root/"wiki/index.md").is_file()
    assert "material-ingest" in result["installed_skills"]
    assert "campaign-planning-workflow.yaml" in result["installed_workflows"]
    assert "resource-inventory-review.yaml" in result["installed_workflows"]
    original=(root/"purpose.md").read_text(encoding="utf-8")
    (root/"purpose.md").write_text("user content",encoding="utf-8")
    init_workspace(root)
    assert (root/"purpose.md").read_text(encoding="utf-8")=="user content"

def test_scan_tracks_new_modified_removed_and_duplicate(tmp_path):
    root=tmp_path/"workspace";init_workspace(root)
    first=root/"inbox"/"one.md";first.write_text("same content",encoding="utf-8")
    second=root/"materials"/"copy.md";second.write_text("same content",encoding="utf-8")
    result=scan_sources(root)
    assert result["summary"]["new"]==2
    assert result["summary"]["duplicates"]==2
    first.write_text("changed",encoding="utf-8")
    assert scan_sources(root)["summary"]["modified"]==1
    second.unlink()
    assert scan_sources(root)["summary"]["removed"]==1

def test_oversized_file_is_not_misreported_as_removed(tmp_path):
    root=tmp_path/"workspace";init_workspace(root)
    source=root/"materials"/"large.bin";source.write_bytes(b"x"*(1024*1024+1))
    assert scan_sources(root,2)["summary"]["new"]==1
    skipped=scan_sources(root,1)
    assert skipped["summary"]["skipped"]==1
    assert skipped["summary"]["removed"]==0
    restored=scan_sources(root,2)
    assert restored["summary"]["unchanged"]==1
    assert restored["summary"]["removed"]==0

def test_search_chinese_and_workflow_yaml(tmp_path):
    root=tmp_path/"workspace";init_workspace(root)
    (root/"wiki"/"retention.md").write_text("# 玩吧用户留存分析\n回访与活跃",encoding="utf-8")
    assert search_workspace(root,"玩吧留存")
    assert search_workspace(root,"campaign planning")

def test_default_workspace_validates(tmp_path):
    root=tmp_path/"workspace";init_workspace(root)
    result=validate_workspace(root)
    assert result["ok"],result["errors"]
