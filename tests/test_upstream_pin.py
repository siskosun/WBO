import json
import subprocess
from pathlib import Path

from wbo.resources import KNOWLEDGE_COMPILER_COMMIT

def test_upstream_commit_metadata_matches_submodule_and_gitlink():
    root=Path(__file__).resolve().parents[1]
    metadata=json.loads((root/"wbo"/"upstream.json").read_text(encoding="utf-8"))
    submodule=subprocess.check_output(["git","-C",str(root/"vendor"/"knowledge-compiler"),"rev-parse","HEAD"],text=True).strip()
    gitlink=subprocess.check_output(["git","-C",str(root),"ls-tree","HEAD","vendor/knowledge-compiler"],text=True).strip().split()
    assert metadata["knowledge_compiler_commit"]==KNOWLEDGE_COMPILER_COMMIT==submodule
    assert gitlink[2]==submodule

def test_package_and_project_versions_match():
    import re
    from wbo import __version__
    root=Path(__file__).resolve().parents[1]
    project=(root/"pyproject.toml").read_text(encoding="utf-8")
    match=re.search('version = "([^"]+)"',project)
    assert match and __version__==match.group(1)
    readme=(root/"README.md").read_text(encoding="utf-8")
    readme_match=re.search(r"\bWBO ([0-9]+(?:\.[0-9]+)+) is a local-first workspace\b",readme)
    assert readme_match and __version__==readme_match.group(1)
    from wbo import __edition__
    import sys
    assert __edition__ in readme
    banner = subprocess.check_output([sys.executable, "-m", "wbo", "--version"], cwd=root, text=True)
    assert banner.strip() == f"WBO {__version__} ({__edition__})"
