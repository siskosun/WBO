from wbo.workspace import init_workspace,builtin_skills
from wbo.cli import _compare_skills,_parser
from wbo.validate import validate_workspace
from pathlib import Path
import re
import argparse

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

def test_validate_reports_builtin_skill_drift(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    target=workspace/"skills"/"material-ingest"/"SKILL.md"
    target.write_text(target.read_text(encoding="utf-8")+"\nLocal change.\n",encoding="utf-8")
    result=validate_workspace(workspace)
    assert any("differs from the installed package" in item["message"] for item in result["warnings"])


def test_validate_rejects_skill_requiring_newer_wbo(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    target=workspace/"skills"/"material-ingest"/"SKILL.md"
    text=target.read_text(encoding="utf-8").replace('min_wbo_version: "0.3.2"','min_wbo_version: "99.0.0"')
    target.write_text(text,encoding="utf-8")
    result=validate_workspace(workspace)
    assert not result["ok"]
    assert any("requires WBO 99.0.0" in item["message"] for item in result["errors"])


def test_documented_wbo_commands_and_flags_exist_in_cli():
    parser=_parser()
    top=parser._subparsers._group_actions[0].choices
    flags=set()
    def walk(current):
        for action in current._actions:
            flags.update(action.option_strings)
            if isinstance(action,argparse._SubParsersAction):
                for child in action.choices.values():walk(child)
    walk(parser)
    root=Path(__file__).resolve().parents[1]
    files=[root/"README.md",root/"templates/AGENTS.md"]+list((root/"skills").glob("*/SKILL.md"))
    unknown=[]
    for path in files:
        for line_no,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
            match=re.search(r"\bwbo\s+([a-z][a-z0-9-]*)(?:\s+([a-z][a-z0-9-]*))?",line)
            if not match:continue
            command,child=match.groups()
            if command not in top:
                unknown.append(f"{path.relative_to(root)}:{line_no}: command {command}")
                continue
            nested=top[command]._subparsers
            if child and nested and child not in nested._group_actions[0].choices:
                unknown.append(f"{path.relative_to(root)}:{line_no}: subcommand {command} {child}")
            for flag in re.findall(r"(?<![\w-])--?[a-zA-Z][a-zA-Z0-9-]*",line):
                if flag not in flags:unknown.append(f"{path.relative_to(root)}:{line_no}: flag {flag}")
    assert not unknown, "\n".join(unknown)
