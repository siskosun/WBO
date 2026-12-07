from __future__ import annotations

import json
from pathlib import Path

_SOURCE_ROOT=Path(__file__).resolve().parents[1]
_PACKAGE_ROOT=Path(__file__).resolve().parent
_PACKAGED_RESOURCES=_PACKAGE_ROOT/"_resources"

def resource_root():
    """Resolve bundled assets in a wheel or in a source checkout."""
    return _PACKAGED_RESOURCES if _PACKAGED_RESOURCES.is_dir() else _SOURCE_ROOT

def resource_path(relative):
    path=resource_root()/relative
    if not path.exists():
        raise FileNotFoundError(f"WBO resource is missing: {relative}. Reinstall the package or initialize its submodules.")
    return path

def _read_upstream():
    path=_PACKAGE_ROOT/"upstream.json"
    data=json.loads(path.read_text(encoding="utf-8"))
    commit=data.get("knowledge_compiler_commit")
    if not isinstance(commit,str) or len(commit)!=40:
        raise ValueError("Invalid Knowledge Compiler commit in wbo/upstream.json")
    return commit

KNOWLEDGE_COMPILER_COMMIT=_read_upstream()
