from wbo.kc import lint_workspace
from wbo.workspace import init_workspace

def test_lint_ignores_inbox_raw_materials_and_run_snapshots(tmp_path,capsys):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    (workspace/"inbox"/"external.md").write_text("[broken](missing-inbox-target.md)",encoding="utf-8")
    (workspace/"materials"/"original.md").write_text("[broken](missing-material-target.md)",encoding="utf-8")
    (workspace/"raw"/"source.md").write_text("[broken](missing-raw-target.md)",encoding="utf-8")
    snapshot=workspace/".wbo"/"runs"/"abc"/"inputs"/"input.md"
    snapshot.parent.mkdir(parents=True);snapshot.write_text("[broken](missing-run-target.md)",encoding="utf-8")
    output=workspace/"outputs"/"runs"/"abc"/"result.md"
    output.parent.mkdir(parents=True);output.write_text("[broken](missing-output-target.md)",encoding="utf-8")
    assert lint_workspace(workspace,strict=True)==0
    report=capsys.readouterr().out
    for name in ("missing-inbox-target","missing-material-target","missing-raw-target","missing-run-target","missing-output-target"):
        assert name not in report
