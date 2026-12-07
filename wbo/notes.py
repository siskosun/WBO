from __future__ import annotations
import re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import quote
import yaml
from . import __version__
from .util import atomic_write_text,sha256_file

NOTE_TYPES={"source-summary":"sources","entity":"entities","concept":"concepts","pattern":"patterns","method":"methods","decision":"decisions","synthesis":"synthesis"}
RESERVED={"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
def _filename(title):
    slug=re.sub(r"[^\w-]+","-",title.strip(),flags=re.UNICODE).strip("-_")
    if not slug:raise ValueError("Title must contain at least one letter or number.")
    if slug.upper() in RESERVED:slug="note-"+slug
    return slug+".md"
def _workspace_source(workspace,source):
    unresolved=workspace/source
    if unresolved.is_symlink():raise ValueError("Symbolic-link sources are not accepted.")
    candidate=unresolved.resolve()
    if not candidate.is_relative_to(workspace.resolve()):raise ValueError("Source must be inside the WBO workspace.")
    if not candidate.is_file():raise FileNotFoundError(f"Source file not found: {source}")
    return candidate
def create_note(workspace,title,note_type="concept",source=None,description=None,tags=None):
    if note_type not in NOTE_TYPES:raise ValueError(f"Unsupported note type: {note_type}")
    title=title.strip()
    if not title:raise ValueError("Title cannot be empty.")
    category=NOTE_TYPES[note_type];folder=workspace/"wiki"/category;folder.mkdir(parents=True,exist_ok=True)
    filename=_filename(title);target=folder/filename
    if target.exists():raise FileExistsError(f"Knowledge note already exists: {target.relative_to(workspace)}")
    now=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    sources=[];provenance="";digest=None
    if source:
        src=_workspace_source(workspace,source);relative=src.relative_to(workspace).as_posix();digest=sha256_file(src)
        source_id=re.sub(r"[^a-z0-9]+","-",src.stem.lower()).strip("-") or "source"
        sources=[{"id":f"{source_id}-{digest[:8]}","resource":"/"+relative,"title":src.stem}]
        provenance=f"\n## Provenance\n\n- Source: {relative}\n- SHA-256: {digest}\n- Registered: {now}\n"
    metadata={"title":title,"type":note_type,"description":description or f"Draft {note_type} note.","status":"draft","tags":tags or [],"sources":sources,"generated":{"by":f"wbo/{__version__}","at":now}}
    frontmatter=yaml.safe_dump(metadata,allow_unicode=True,sort_keys=False).strip()
    heading=title.replace("#","\\#")
    body=f"---\n{frontmatter}\n---\n\n# {heading}\n\n## Summary\n\n## Facts\n\n## Calculations\n\n## Inferences\n\n## Unknowns and limitations\n\n## Related assets\n{provenance}"
    atomic_write_text(target,body)
    index=folder/"index.md"
    if not index.exists():atomic_write_text(index,f"# {category.title()}\n\n")
    existing=index.read_text(encoding="utf-8")
    encoded=quote(filename,safe="-_.")
    safe_title=title.replace("[","\\[").replace("]","\\]")
    entry=f"- [{safe_title}]({encoded}): Draft note.\n"
    if entry not in existing:atomic_write_text(index,existing.rstrip()+"\n\n"+entry)
    return {"status":"created","path":target.relative_to(workspace).as_posix(),"index":index.relative_to(workspace).as_posix(),"type":note_type,"source_sha256":digest}
