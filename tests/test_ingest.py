from wbo.workspace import init_workspace
from wbo.ingest import ingest_source

def test_plain_text_ingest_is_copy_only_and_idempotent(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.md";source.write_text("# Source\nA stable method.",encoding="utf-8")
    first=ingest_source(workspace,source)
    second=ingest_source(workspace,source)
    assert first["status"]=="copied"
    assert second["status"]=="unchanged"
    assert (workspace/first["raw_path"]).read_text(encoding="utf-8")==source.read_text(encoding="utf-8")

def test_reject_unsupported_file(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=tmp_path/"notes.exe";source.write_text("no",encoding="utf-8")
    try:ingest_source(workspace,source)
    except ValueError as exc:assert "Unsupported" in str(exc)
    else:raise AssertionError("Unsupported extension must fail")
