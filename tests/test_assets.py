from wbo.assets import skill_update
from wbo.workspace import builtin_skills,init_workspace

def test_skill_update_previews_then_backs_up_and_applies(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    target=workspace/"skills"/"material-ingest"/"SKILL.md"
    target.write_text(target.read_text(encoding="utf-8")+"\nLocal change.\n",encoding="utf-8")
    preview=skill_update(workspace,builtin_skills(),"material-ingest",apply=False)
    assert preview["status"]=="preview"
    assert "Local change" in target.read_text(encoding="utf-8")
    result=skill_update(workspace,builtin_skills(),"material-ingest",apply=True)
    assert result["status"]=="updated"
    assert result["backup"]
    assert "Local change" in (workspace/result["backup"]/"SKILL.md").read_text(encoding="utf-8")
    assert "Local change" not in target.read_text(encoding="utf-8")
