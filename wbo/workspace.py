from __future__ import annotations
import json,os,shutil
from pathlib import Path
from .filesystem import is_platform_metadata
from .util import write_json,safe_path
from .resources import resource_path

DIRS=("inbox","materials","raw","wiki/sources","wiki/entities","wiki/concepts","wiki/patterns","wiki/methods","wiki/decisions","wiki/synthesis","skills","workflows","templates","outputs","report-checks","manifests","logs")
REQUIRED_IGNORES=("inbox/","materials/","raw/","outputs/","manifests/","logs/",".wbo/")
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

- [Agent instructions](AGENTS.md)
- [Purpose](purpose.md)
- [Knowledge Wiki](wiki/index.md)
- [Audit Log](log.md)
""",
"log.md":"# Audit Log\n\nAppend dated entries. Preserve historical entries.\n",
"report-checks/README.md":"# Report Checks\n\nStore numeric, quality, query receipt and evidence manifests here or in run-scoped outputs/. Never commit private query metadata or data. Run wbo report validate, wbo data validate, wbo data receipt, or wbo report evidence-validate for a single manifest; wbo validate checks recognized manifests here and in outputs/.\n",
"wiki/index.md":"# Knowledge Wiki\n\nCompiled, source-linked knowledge. Raw source material remains in raw/.\n\n- [Sources](sources/index.md)\n- [Entities](entities/index.md)\n- [Concepts](concepts/index.md)\n- [Patterns](patterns/index.md)\n- [Methods](methods/index.md)\n- [Decisions](decisions/index.md)\n- [Synthesis](synthesis/index.md)\n",
"wiki/sources/index.md":"# Sources\n\n","wiki/entities/index.md":"# Entities\n\n","wiki/concepts/index.md":"# Concepts\n\n","wiki/patterns/index.md":"# Patterns\n\n","wiki/methods/index.md":"# Methods\n\n","wiki/decisions/index.md":"# Decisions\n\n","wiki/synthesis/index.md":"# Synthesis\n\n",
".gitignore":"# Local-only source material and runtime state\ninbox/\nmaterials/\nraw/\noutputs/\nmanifests/\nlogs/\n.wbo/\n*.parquet\n*.csv\n*.xlsx\n*.xls\n*.docx\n*.pptx\n*.pdf\n.env\n.env.*\n"
}
LEGACY={"sources":"sources","entities":"entities","concepts":"concepts","patterns":"patterns","methods":"methods","decisions":"decisions","synthesis":"synthesis"}
def _repo_root():return Path(__file__).resolve().parents[1]
def builtin_skills():return resource_path("skills")
def _copy_tree_additive(source,target):
    copied=[]
    if not source.is_dir() or source.resolve()==target.resolve():return copied
    if target.is_symlink():raise ValueError(f"Symbolic link is not allowed: {target}")
    target.mkdir(parents=True,exist_ok=True)
    for item in source.rglob("*"):
        if not item.is_file() or item.is_symlink() or is_platform_metadata(item):continue
        if "__pycache__" in item.parts or item.suffix.lower() in {".pyc",".pyo"}:continue
        dest=safe_path(target,item.relative_to(source))
        if not dest.exists():
            dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(item,dest);copied.append(dest.as_posix())
    return copied
def _migrate_legacy(root):
    copied=[];legacy=safe_path(root,"knowledge")
    if not legacy.is_dir():return copied
    for old,new in LEGACY.items():copied.extend(_copy_tree_additive(safe_path(legacy,old),safe_path(root,"wiki/"+new)))
    return [Path(path).relative_to(root).as_posix() for path in copied]
def _ensure_gitignore(root):
    path=safe_path(root,".gitignore");existing=path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing=[entry for entry in REQUIRED_IGNORES if entry not in existing]
    if missing:
        with path.open("a",encoding="utf-8") as handle:
            if existing and existing[-1]!="":handle.write("\n")
            handle.write("# WBO local/private workspace data\n"+"\n".join(missing)+"\n")
    return missing
def _configure_obsidian(root):
    target=safe_path(root,'.obsidian/app.json')
    if target.is_symlink():raise ValueError('Obsidian app.json must not be a symbolic link.')
    existing={}
    if target.exists():
        existing=json.loads(target.read_text(encoding='utf-8'))
        if not isinstance(existing,dict):raise ValueError('Obsidian app.json must contain a JSON object.')
    preset=json.loads(resource_path('templates/obsidian/app.json').read_text(encoding='utf-8'))
    merged=dict(existing)
    for key,value in preset.items():
        if key=='userIgnoreFilters':
            current=merged.get(key,[])
            if not isinstance(current,list) or any(not isinstance(item,str) for item in current):
                raise ValueError('Obsidian userIgnoreFilters must be a list of strings.')
            merged[key]=list(dict.fromkeys(current+value))
        else:merged.setdefault(key,value)
    write_json(target,merged)
    ignore=safe_path(root,'.gitignore')
    lines=ignore.read_text(encoding='utf-8').splitlines() if ignore.exists() else []
    entry='.obsidian/workspace*.json'
    if entry not in lines:
        with ignore.open('a',encoding='utf-8') as handle:
            if lines and lines[-1]!='':handle.write(chr(10))
            handle.write(entry+chr(10))
    return target.relative_to(root).as_posix()
def init_workspace(path,name=None,install_skills=True,obsidian=False):
    root=path.expanduser().resolve()
    if root.is_relative_to(_repo_root().resolve()) and (_repo_root()/".git").exists():
        raise ValueError("Create the workspace outside the WBO source checkout.")
    root.mkdir(parents=True,exist_ok=True);created=[];installed=[];installed_workflows=[];installed_templates=[]
    for rel in DIRS:
        target=safe_path(root,rel)
        if not target.exists():target.mkdir(parents=True,exist_ok=True);created.append(rel+"/")
    for rel,content in DEFAULTS.items():
        target=safe_path(root,rel)
        if not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(content,encoding="utf-8");created.append(rel)
    agents=safe_path(root,"AGENTS.md")
    if agents.is_symlink():raise ValueError("Workspace AGENTS.md must not be a symbolic link.")
    if not agents.exists():
        shutil.copy2(resource_path("templates/AGENTS.md"),agents)
        created.append("AGENTS.md")
    config=safe_path(root,".wbo/config.json")
    if not config.exists():
        write_json(config,{"schema_version":1,"workspace_name":name or root.name,"source_roots":["inbox","materials"]});created.append(".wbo/config.json")
    ignore_added=_ensure_gitignore(root);migrated=_migrate_legacy(root)
    obsidian_config=_configure_obsidian(root) if obsidian else None
    if install_skills:
        for source in sorted(builtin_skills().iterdir()):
            if source.is_dir() and (source/"SKILL.md").is_file():
                target=safe_path(root,"skills/"+source.name)
                if not target.exists():shutil.copytree(source,target);installed.append(source.name)
        for source in sorted(resource_path("examples").glob("*.yaml")):
            target=safe_path(root,"workflows/"+source.name)
            if not target.exists():shutil.copy2(source,target);installed_workflows.append(source.name)
        copied=_copy_tree_additive(resource_path("templates"),safe_path(root,"templates"))
        installed_templates=[Path(item).relative_to(root).as_posix() for item in copied]
    return {"workspace":str(root),"created":created,"installed_skills":installed,"installed_workflows":installed_workflows,"installed_templates":installed_templates,"migrated_legacy_knowledge":migrated,"gitignore_entries_added":ignore_added,"obsidian_config":obsidian_config}
def resolve_workspace(explicit=None, *, allow_unconfigured=False):
    selected = explicit or os.environ.get("WBO_WORKSPACE")
    root = Path(selected or Path.cwd()).expanduser().resolve()
    if not root.is_dir() or not safe_path(root, ".wbo/config.json").is_file():
        if allow_unconfigured and not selected:
            return None
        raise ValueError(f"Not a WBO workspace: {root}. Run 'wbo init <path>' first.")
    return root
