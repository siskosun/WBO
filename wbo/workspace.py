from __future__ import annotations
import os,shutil
from pathlib import Path
from .util import write_json

DIRS=("inbox","materials","raw","wiki/sources","wiki/entities","wiki/concepts","wiki/patterns","wiki/methods","wiki/decisions","wiki/synthesis","skills","workflows","templates","outputs","manifests","logs")
DEFAULTS={
"purpose.md":"""---
title: WBO Workspace Purpose
type: teleology
status: stable
tags: [wbo, workspace]
---
# Purpose

Describe the work this workspace supports, its scope, and its boundaries.

## Principles
- Preserve original source files.
- Distinguish facts, calculations, inferences, and unknowns.
- Keep knowledge, Skills, and Workflows separate.
- Review substantive changes before updating authoritative assets.
""",
"index.md":"""---
okf_version: "0.3"
title: WBO Workspace Index
description: Entry point for this local knowledge workspace.
---

# Workspace Index

- [Purpose](purpose.md)
- [Knowledge Wiki](wiki/index.md)
- [Audit Log](log.md)
""",
"log.md":"# Audit Log\n\nAppend dated entries. Preserve historical entries.\n",
"wiki/index.md":"# Knowledge Wiki\n\nCompiled, source-linked knowledge. Raw source material remains in raw/.\n\n- [Sources](sources/index.md)\n- [Entities](entities/index.md)\n- [Concepts](concepts/index.md)\n- [Patterns](patterns/index.md)\n- [Methods](methods/index.md)\n- [Decisions](decisions/index.md)\n- [Synthesis](synthesis/index.md)\n",
"wiki/sources/index.md":"# Sources\n\n","wiki/entities/index.md":"# Entities\n\n","wiki/concepts/index.md":"# Concepts\n\n","wiki/patterns/index.md":"# Patterns\n\n","wiki/methods/index.md":"# Methods\n\n","wiki/decisions/index.md":"# Decisions\n\n","wiki/synthesis/index.md":"# Synthesis\n\n",
".gitignore":"# Local-only source material and runtime state\ninbox/\nmaterials/\nraw/\noutputs/\nmanifests/\nlogs/\n.wbo/\n*.parquet\n*.csv\n*.xlsx\n*.xls\n*.docx\n*.pptx\n*.pdf\n.env\n.env.*\n"
}
LEGACY={"sources":"sources","entities":"entities","concepts":"concepts","patterns":"patterns","methods":"methods","decisions":"decisions","synthesis":"synthesis"}
def builtin_skills():return Path(__file__).resolve().parents[1]/"skills"
def _migrate_legacy(root):
    copied=[];legacy=root/"knowledge"
    if not legacy.is_dir():return copied
    for old,new in LEGACY.items():
        source=legacy/old;target=root/"wiki"/new
        if not source.is_dir():continue
        for path in source.rglob("*"):
            if path.is_file() and not path.is_symlink():
                dest=target/path.relative_to(source)
                if not dest.exists():
                    dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest);copied.append(dest.relative_to(root).as_posix())
    return copied
def init_workspace(path,name=None,install_skills=True):
    root=path.expanduser().resolve();root.mkdir(parents=True,exist_ok=True);created=[];installed=[]
    for rel in DIRS:
        target=root/rel
        if not target.exists():target.mkdir(parents=True,exist_ok=True);created.append(rel+"/")
    for rel,content in DEFAULTS.items():
        target=root/rel
        if not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(content,encoding="utf-8");created.append(rel)
    config=root/".wbo"/"config.json"
    if not config.exists():
        write_json(config,{"schema_version":1,"workspace_name":name or root.name,"source_roots":["inbox","materials"]});created.append(".wbo/config.json")
    migrated=_migrate_legacy(root)
    if install_skills:
        for source in sorted(builtin_skills().iterdir()):
            if source.is_dir() and (source/"SKILL.md").is_file():
                target=root/"skills"/source.name
                if not target.exists():shutil.copytree(source,target);installed.append(source.name)
    return {"workspace":str(root),"created":created,"installed_skills":installed,"migrated_legacy_knowledge":migrated}
def resolve_workspace(explicit=None):
    root=Path(explicit or os.environ.get("WBO_WORKSPACE") or Path.cwd()).expanduser().resolve()
    if not root.is_dir() or not (root/".wbo"/"config.json").is_file():raise ValueError(f"Not a WBO workspace: {root}. Run 'wbo init <path>' first.")
    return root
