from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

def main(wheel_directory):
    wheels=sorted(Path(wheel_directory).glob("*.whl"))
    if len(wheels)!=1:
        raise SystemExit(f"Expected one wheel in {wheel_directory}; found {len(wheels)}")
    wheel=wheels[0]
    required=[
        "wbo/upstream.json",
        "wbo/_resources/skills/material-ingest/SKILL.md",
        "wbo/_resources/templates/AGENTS.md",
        "wbo/_resources/examples/campaign-planning-workflow.yaml",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_lint.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_query.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/okf.py",
        "wbo/_resources/vendor/knowledge-compiler/LICENSE",
    ]
    with zipfile.ZipFile(wheel) as archive:
        names=set(archive.namelist())
        missing=[name for name in required if name not in names]
        if missing:raise SystemExit("Wheel is missing required resources: "+", ".join(missing))
    with tempfile.TemporaryDirectory(prefix="wbo-wheel-") as temp:
        root=Path(temp);target=root/"site";target.mkdir()
        subprocess.run([sys.executable,"-m","pip","install","--no-deps","--target",str(target),str(wheel)],check=True)
        workspace=root/"workspace";env=os.environ.copy();env["PYTHONPATH"]=str(target)
        subprocess.run([sys.executable,"-m","wbo","init",str(workspace)],cwd=root,env=env,check=True)
        assert (workspace/"AGENTS.md").is_file()
        assert (workspace/"skills"/"material-ingest"/"SKILL.md").is_file()
        assert (workspace/"workflows"/"campaign-planning-workflow.yaml").is_file()
        subprocess.run([sys.executable,"-m","wbo","lint","--strict","-w",str(workspace)],cwd=root,env=env,check=True)

if __name__=="__main__":
    main(sys.argv[1])
