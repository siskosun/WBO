import json
from pathlib import Path
from datetime import datetime,timezone
from .util import sha256_file,write_json
def scan(w):
 mf=w/"manifests/sources.json";old={}
 if mf.exists():old={x["path"]:x for x in json.loads(mf.read_text()).get("items",[])}
 items=[];removed=[]
 for root in (w/"inbox",w/"materials"):
  for p in sorted(root.rglob("*")):
   rel=p.relative_to(w).as_posix()
   if p.is_symlink() or not p.is_file() or any(x.startswith(".") or x in (".git",".wbo") for x in p.relative_to(w).parts):continue
   h=sha256_file(p);prev=old.get(rel);state="unchanged" if prev and prev["sha256"]==h else "modified" if prev else "new"
   items.append({"path":rel,"sha256":h,"size":p.stat().st_size,"state":state})
 current={x["path"] for x in items};removed=[{"path":k,"sha256":v["sha256"],"state":"removed"} for k,v in old.items() if k not in current]
 byhash={}
 for x in items:byhash.setdefault(x["sha256"],[]).append(x["path"])
 for x in items:
  dup=[p for p in byhash[x["sha256"]] if p!=x["path"]]
  if dup:x["duplicates"]=dup
 now=datetime.now(timezone.utc).isoformat();result={"schema_version":1,"scanned_at":now,"items":items,"removed":removed,"summary":{"files":len(items),"new":sum(x["state"]=="new" for x in items),"modified":sum(x["state"]=="modified" for x in items),"unchanged":sum(x["state"]=="unchanged" for x in items),"removed":len(removed)}}
 write_json(mf,result)
 with (w/"manifests/source-history.jsonl").open("a",encoding="utf-8") as f:
  for x in items+removed:
   if x["state"]!="unchanged":f.write(json.dumps({"at":now,**x},ensure_ascii=False)+"\n")
 return result
