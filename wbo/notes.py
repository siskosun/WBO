from __future__ import annotations
import re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import quote
import yaml
from . import __version__
from .util import atomic_write_text,safe_path
from .source_registry import load_registry,lookup_path,reference,verify_version
from .ingest import ingest_source

NOTE_TYPES={"source-summary":"sources","entity":"entities","concept":"concepts","pattern":"patterns","method":"methods","decision":"decisions","synthesis":"synthesis"}
RESERVED={"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
def _filename(title):
    slug=re.sub(r"[^\w-]+","-",title.strip(),flags=re.UNICODE).strip("-_")
    if not slug:raise ValueError("Title must contain at least one letter or number.")
    if slug.upper() in RESERVED:slug="note-"+slug
    return slug+".md"
def _workspace_source(workspace,source):
    candidate=safe_path(workspace,source)
    if not candidate.is_file():raise FileNotFoundError(f"Source file not found: {source}")
    return candidate
def _append_index_entry(path,heading,entry):
    if not path.exists():atomic_write_text(path,heading+"\n\n")
    existing=path.read_text(encoding="utf-8")
    if entry in existing:return
    if heading in existing:
        updated=existing.rstrip()+"\n"+entry
    else:
        updated=existing.rstrip()+"\n\n"+heading+"\n\n"+entry
    atomic_write_text(path,updated)
def create_note(workspace,title,note_type="concept",source=None,description=None,tags=None):
    if note_type not in NOTE_TYPES:raise ValueError(f"Unsupported note type: {note_type}")
    title=title.strip()
    if not title:raise ValueError("Title cannot be empty.")
    category=NOTE_TYPES[note_type];folder=safe_path(workspace,"wiki/"+category);folder.mkdir(parents=True,exist_ok=True)
    filename=_filename(title);target=safe_path(workspace,folder/filename)
    if target.exists():raise FileExistsError(f"Knowledge note already exists: {target.relative_to(workspace)}")
    now=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    sources=[];provenance="";digest=None
    source_values=[source] if isinstance(source,(str,Path)) else (source or [])
    for value in source_values:
        src=_workspace_source(workspace,value);relative=src.relative_to(workspace).as_posix()
        match=lookup_path(load_registry(workspace),relative)
        if not match:
            receipt=ingest_source(workspace,src)
            match=lookup_path(load_registry(workspace),receipt["material_path"])
        record,version=match
        errors=verify_version(workspace,version)
        if errors:raise ValueError("; ".join(errors))
        ref=reference(record,version)
        if ref not in sources:sources.append(ref)
        digest=version["sha256"]
    if sources:
        provenance="\n## Provenance\n\nExact source IDs, SHA-256 versions and archived paths are recorded in the frontmatter.\n"
    metadata={"title":title,"type":note_type,"description":description or f"Draft {note_type} note.","status":"draft","tags":tags or [],"sources":sources,"generated":{"by":f"wbo/{__version__}","at":now}}
    frontmatter=yaml.safe_dump(metadata,allow_unicode=True,sort_keys=False).strip()
    heading=title.replace("#","\\#")
    body=f"---\n{frontmatter}\n---\n\n# {heading}\n\n## Summary\n\n## Facts\n\n## Calculations\n\n## Inferences\n\n## Unknowns and limitations\n\n## Related assets\n{provenance}"
    atomic_write_text(target,body)
    encoded=quote(filename,safe="-_.");safe_title=title.replace("[","\\[").replace("]","\\]")
    category_index=safe_path(workspace,folder/"index.md")
    _append_index_entry(category_index,f"# {category.title()}",f"- [{safe_title}]({encoded}): Draft note.\n")
    root_index=safe_path(workspace,"index.md")
    root_link=quote(f"wiki/{category}/{filename}",safe="/-_.")
    _append_index_entry(root_index,"## Knowledge Notes",f"- [{safe_title}]({root_link})\n")
    return {"status":"created","path":target.relative_to(workspace).as_posix(),"index":category_index.relative_to(workspace).as_posix(),"root_index":"index.md","type":note_type,"source_sha256":digest,"sources":sources}
