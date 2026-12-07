from wbo.workspace import init_workspace,builtin_skills
from wbo.cli import _compare_skills

def test_skill_check_detects_local_edits(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    current=_compare_skills(builtin_skills(),workspace/"skills")
    assert current["summary"]["modified"]==0
    target=workspace/"skills"/"material-ingest"/"SKILL.md"
    target.write_text(target.read_text(encoding="utf-8")+"\nLocal addition.\n",encoding="utf-8")
    changed=_compare_skills(builtin_skills(),workspace/"skills")
    item=next(x for x in changed["skills"] if x["name"]=="material-ingest")
    assert item["status"]=="modified"
    assert "SKILL.md" in item["changed_files"]
