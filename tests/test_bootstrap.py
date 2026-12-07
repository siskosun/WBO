import json
from wbo.cli import main
from wbo.workspace import init_workspace

def test_init_generates_and_preserves_agents(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    agents=workspace/"AGENTS.md"
    assert agents.is_file()
    assert "wbo run finish" in agents.read_text(encoding="utf-8")
    agents.write_text("User instructions",encoding="utf-8")
    init_workspace(workspace)
    assert agents.read_text(encoding="utf-8")=="User instructions"

def test_target_override_and_preview_then_export(tmp_path,monkeypatch,capsys):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    destination=tmp_path/"client"/"skills"
    monkeypatch.setenv("WBO_WORKSPACE",str(workspace));monkeypatch.setenv("WBO_SKILLS_DIR",str(destination))
    assert main(["skills","targets"])==0
    assert json.loads(capsys.readouterr().out)[0]["path"]==str(destination.resolve())
    assert main(["skills","export","--auto","--sync"])==0
    assert not destination.exists()
    assert main(["skills","export","--auto","--sync","--apply"])==0
    assert (destination/"workflow-runner"/"SKILL.md").is_file()
