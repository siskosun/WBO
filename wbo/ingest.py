from __future__ import annotations
import json,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
from .util import sha256_file

SUPPORTED={".pdf",".pptx",".docx",".xlsx",".xls",".csv",".md",".txt"}
def _record(workspace,payload):
    path=workspace/"manifests"/"ingest-history.jsonl";path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a",encoding="utf-8") as handle:handle.write(json.dumps(payload,ensure_ascii=False)+"\n")
def ingest_source(workspace,source,force=False,max_rows=None):
    src=Path(source).expanduser()
    if not src.exists() or not src.is_file():raise FileNotFoundError(f"Source must be an existing local file: {src}")
    if src.is_symlink():raise ValueError("Symbolic-link sources are not accepted.")
    if max_rows is not None and max_rows<1:raise ValueError("--max-rows must be positive")
    src=src.resolve();suffix=src.suffix.lower()
    if suffix not in SUPPORTED:raise ValueError(f"Unsupported source extension: {suffix}")
    digest=sha256_file(src);now=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    raw=workspace/"raw";raw.mkdir(parents=True,exist_ok=True)
    if suffix in {".md",".txt"}:
        target=raw/(src.stem+".md")
        if target.exists() and sha256_file(target)!=digest:target=raw/f"{src.stem}-{digest[:8]}.md"
        existed=target.exists()
        if force or not existed:shutil.copyfile(src,target)
        result={"status":"unchanged" if existed and not force else "copied","source":str(src),"source_sha256":digest,"raw_path":target.relative_to(workspace).as_posix(),"note":"Plain-text source copied verbatim; semantic compilation is still required."}
    else:
        script=Path(__file__).resolve().parents[1]/"vendor"/"knowledge-compiler"/"scripts"/"extract_source.py"
        if not script.is_file():raise FileNotFoundError("Knowledge Compiler submodule is missing. Run: git submodule update --init --recursive")
        before={p.relative_to(workspace).as_posix():sha256_file(p) for p in raw.rglob("*.md") if p.is_file()}
        command=[sys.executable,str(script),str(src),"--vault",str(workspace)]
        if force:command.append("--force")
        if max_rows is not None:command.extend(["--max-rows",str(max_rows)])
        completed=subprocess.run(command,capture_output=True,text=True,check=False)
        after={p.relative_to(workspace).as_posix():sha256_file(p) for p in raw.rglob("*.md") if p.is_file()}
        changed=[path for path,digest_now in after.items() if before.get(path)!=digest_now]
        result={"status":"extracted" if completed.returncode==0 else "failed","source":str(src),"source_sha256":digest,"raw_paths":changed,"stdout":completed.stdout[-12000:],"stderr":completed.stderr[-12000:],"return_code":completed.returncode}
        if completed.returncode!=0:
            _record(workspace,{"at":now,**result})
            raise RuntimeError(f"Knowledge Compiler extraction failed (exit {completed.returncode}).\n{completed.stderr[-4000:]}")
    _record(workspace,{"at":now,**result})
    return result
