from __future__ import annotations
import json
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from .util import sha256_file,write_json

def scan_sources(workspace:Path,max_file_mb:int=100)->dict:
    if max_file_mb<1:raise ValueError("max_file_mb must be positive")
    manifest_path=workspace/"manifests"/"sources.json";previous={}
    if manifest_path.exists():
        previous={item["path"]:item for item in json.loads(manifest_path.read_text(encoding="utf-8")).get("items",[])}
    records=[];skipped=[];hashes=defaultdict(list);seen=set();max_bytes=max_file_mb*1024*1024
    for root in (workspace/"inbox",workspace/"materials"):
        if not root.exists():continue
        for path in sorted(root.rglob("*")):
            relative=path.relative_to(workspace)
            if path.is_symlink() or not path.is_file() or any(part.startswith(".") or part in {".git",".wbo"} for part in relative.parts):continue
            name=relative.as_posix();seen.add(name);size=path.stat().st_size
            if size>max_bytes:
                old=previous.get(name,{})
                records.append({"path":name,"name":path.name,"extension":path.suffix.lower(),"size_bytes":size,"sha256":old.get("sha256"),"state":"skipped"})
                skipped.append({"path":name,"reason":"file_too_large","size_bytes":size});continue
            digest=sha256_file(path);old=previous.get(name)
            state="unchanged" if old and old.get("sha256")==digest else ("modified" if old else "new")
            record={"path":name,"name":path.name,"extension":path.suffix.lower(),"size_bytes":size,"modified_at":datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),"sha256":digest,"state":state}
            records.append(record);hashes[digest].append(name)
    removed=[{"path":name,"sha256":item.get("sha256"),"state":"removed"} for name,item in previous.items() if name not in seen]
    for item in records:
        if not item.get("sha256"):continue
        duplicates=[name for name in hashes[item["sha256"]] if name!=item["path"]]
        if duplicates:item["duplicate_paths"]=duplicates
    now=datetime.now(timezone.utc).isoformat()
    summary={"files":len(records),"scanned":sum(x["state"]!="skipped" for x in records),"new":sum(x["state"]=="new" for x in records),"modified":sum(x["state"]=="modified" for x in records),"unchanged":sum(x["state"]=="unchanged" for x in records),"duplicates":sum("duplicate_paths" in x for x in records),"skipped":len(skipped),"removed":len(removed)}
    payload={"schema_version":1,"scanned_at":now,"items":records,"skipped":skipped,"removed":removed,"summary":summary}
    write_json(manifest_path,payload)
    history=workspace/"manifests"/"source-history.jsonl";history.parent.mkdir(parents=True,exist_ok=True)
    with history.open("a",encoding="utf-8") as handle:
        for item in records+removed:
            if item["state"] not in {"unchanged","skipped"}:handle.write(json.dumps({"recorded_at":now,**item},ensure_ascii=False)+"\n")
    return payload
