from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

def run(workspace,*args,env):
    subprocess.run([sys.executable,"-m","wbo",*map(str,args)],cwd=Path(__file__).resolve().parents[1],env=env,check=True)

def main():
    with tempfile.TemporaryDirectory(prefix="wbo-ci-") as temp:
        root=Path(temp);workspace=root/"workspace";skills=root/"agent-skills"
        env=os.environ.copy();env["WBO_WORKSPACE"]=str(workspace);env["WBO_SKILLS_DIR"]=str(skills)
        run(workspace,"init",workspace,env=env)
        run(workspace,"status",env=env)
        run(workspace,"review","list",env=env)
        run(workspace,"skills","targets",env=env)
        run(workspace,"skills","export","--auto","--sync",env=env)
        assert not skills.exists()
        run(workspace,"skills","export","--auto","--sync","--apply",env=env)
        assert (skills/"workflow-runner"/"SKILL.md").is_file()
        (workspace/"materials"/"source.md").write_text("# CI source\nA source fixture.\n",encoding="utf-8")
        (workspace/"inbox"/"external.md").write_text("[broken](missing-inbox-target.md)",encoding="utf-8")
        run(workspace,"ingest","materials/source.md",env=env)
        run(workspace,"note","new","CI source summary","--type","source-summary","--source","materials/source.md",env=env)
        run(workspace,"skills","check",env=env)
        run(workspace,"skills","update","material-ingest",env=env)
        run(workspace,"validate",env=env)
        run(workspace,"workflows","validate",env=env)
        run(workspace,"lint","--strict",env=env)

if __name__=="__main__":
    main()
