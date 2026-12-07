from __future__ import annotations
import json,math,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
from .manifest import scan_sources
from .util import sha256_file

SUPPORTED={".pdf",".pptx",".docx",".xlsx",".csv",".md",".txt"}
def _record(workspace,payload):
    path=workspace/"manifests"/"ingest-history.jsonl";path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a",encoding="utf-8") as handle:
        handle.write(json.dumps(payload,ensure_ascii=False)+"\n");handle.flush()
def _inside(path,root):
    try:return path.resolve().is_relative_to(root.resolve())
    except (OSError,ValueError):return False
def _stage_source(workspace,source,digest):
    inbox=workspace/"inbox";materials=workspace/"materials"
    if _inside(source,inbox) or _inside(source,materials):return source
    materials.mkdir(parents=True,exist_ok=True)
    target=materials/source.name
    if target.exists():
        if target.is_file() and sha256_file(target)==digest:return target
        target=materials/f"{source.stem}-{digest[:8]}{source.suffix}"
        if target.exists() and sha256_file(target)==digest:return target
        if target.exists():target=materials/f"{source.stem}-{digest}{source.suffix}"
    if not target.exists():shutil.copy2(source,target)
    return target
def _raw_text_target(raw,material,digest):
    target=raw/(material.stem+".md")
    if target.exists() and sha256_file(target)!=digest:target=raw/f"{material.stem}-{digest[:8]}.md"
    return target
def ingest_source(workspace,source,force=False,max_rows=None):
    original=Path(source).expanduser()
    if not original.exists() or not original.is_file():raise FileNotFoundError(f"Source must be an existing local file: {original}")
    if original.is_symlink():raise ValueError("Symbolic-link sources are not accepted.")
    if max_rows is not None and max_rows<1:raise ValueError("--max-rows must be positive")
    original=original.resolve();suffix=original.suffix.lower()
    if suffix not in SUPPORTED:raise ValueError(f"Unsupported source extension: {suffix}. Supported: {', '.join(sorted(SUPPORTED))}")
    digest=sha256_file(original);now=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    material=_stage_source(workspace,original,digest);material_rel=material.relative_to(workspace).as_posix()
    scan_limit=max(100,math.ceil(material.stat().st_size/(1024*1024)))
    manifest=scan_sources(workspace,scan_limit)
    raw=workspace/"raw";raw.mkdir(parents=True,exist_ok=True)
    common={"source_original":str(original),"material_path":material_rel,"source_sha256":digest,"manifest_summary":manifest["summary"]}
    if suffix in {".md",".txt"}:
        target=_raw_text_target(raw,material,digest);existed=target.exists()
        if force or not existed:shutil.copyfile(material,target)
        result={"status":"unchanged" if existed and not force else "copied","raw_paths":[target.relative_to(workspace).as_posix()],**common,"note":"Plain-text source copied verbatim; semantic compilation is still required."}
    else:
        script=Path(__file__).resolve().parents[1]/"vendor"/"knowledge-compiler"/"scripts"/"extract_source.py"
        if not script.is_file():raise FileNotFoundError("Knowledge Compiler submodule is missing. Run: git submodule update --init --recursive")
        before={p.relative_to(workspace).as_posix():sha256_file(p) for p in raw.rglob("*.md") if p.is_file()}
        command=[sys.executable,str(script),str(material),"--vault",str(workspace)]
        if force:command.append("--force")
        if max_rows is not None:command.extend(["--max-rows",str(max_rows)])
        completed=subprocess.run(command,capture_output=True,text=True,check=False)
        after={p.relative_to(workspace).as_posix():sha256_file(p) for p in raw.rglob("*.md") if p.is_file()}
        changed=[path for path,value in after.items() if before.get(path)!=value]
        if not changed:
            changed=[path for path in after if digest in (workspace/path).read_text(encoding="utf-8",errors="replace")]
        result={"status":"extracted" if completed.returncode==0 else "failed","raw_paths":changed,"stdout":completed.stdout[-12000:],"stderr":completed.stderr[-12000:],"return_code":completed.returncode,**common}
        if completed.returncode!=0:
            _record(workspace,{"at":now,**result})
            raise RuntimeError(f"Knowledge Compiler extraction failed (exit {completed.returncode}).\n{completed.stderr[-4000:]}")
    _record(workspace,{"at":now,**result})
    return result
