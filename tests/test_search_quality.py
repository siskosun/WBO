from wbo.ingest import ingest_source
from wbo.notes import create_note
from wbo.search import search_workspace
from wbo.workspace import init_workspace

def test_default_search_excludes_raw_and_explicit_raw_marks_superseded(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"inbox"/"metric.md";source.write_text("metric_unique 10",encoding="utf-8")
    first=ingest_source(workspace,source)
    note=create_note(workspace,"Metric summary","source-summary",first["material_path"])
    source.write_text("metric_unique 20",encoding="utf-8")
    ingest_source(workspace,source)
    default=search_workspace(workspace,"metric_unique")
    assert not any(item["source_plane"]=="raw" for item in default)
    raw=search_workspace(workspace,"metric_unique",scope="raw")
    statuses={item["path"]:item["source_review_status"] for item in raw}
    assert statuses[first["raw_paths"][0]]=="superseded"
    assert any(status=="current" for status in statuses.values())

def test_query_terms_are_deduplicated_and_frontmatter_not_used_as_snippet(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    note=workspace/"wiki"/"concepts"/"body.md"
    note.write_text("---\ntitle: secret_frontmatter_word\ntype: concept\n---\n\n# Heading\n\nunique_body_evidence appears here.",encoding="utf-8")
    result=search_workspace(workspace,"unique_body_evidence unique_body_evidence",scope="wiki")
    assert result
    assert "unique_body_evidence" in result[0]["snippet"]
    assert "secret_frontmatter_word" not in result[0]["snippet"]


def test_frontmatter_aliases_and_tags_are_searchable_without_leaking_into_snippet(tmp_path):
    workspace=tmp_path/'workspace';init_workspace(workspace)
    note=workspace/'wiki'/'concepts'/'retention.md'
    note.write_text('---\ntitle: 留存机制\naliases: [cohort_retention_alias]\ntags: [retention_tag]\ndescription: 用户留存分析\n---\n\n正文没有目标词。',encoding='utf-8')
    alias=search_workspace(workspace,'cohort_retention_alias',scope='wiki')
    assert alias and alias[0]['path']=='wiki/concepts/retention.md'
    assert alias[0]['title']=='留存机制'
    assert 'cohort_retention_alias' not in alias[0]['snippet']
    tag=search_workspace(workspace,'retention_tag',scope='wiki')
    assert tag and tag[0]['path']=='wiki/concepts/retention.md'
