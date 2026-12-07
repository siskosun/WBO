import hashlib,json,os
from pathlib import Path
def sha256_file(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def write_json(p,v):
 p.parent.mkdir(parents=True,exist_ok=True); t=p.with_suffix(p.suffix+".tmp")
 with t.open("w",encoding="utf-8") as f:json.dump(v,f,ensure_ascii=False,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
 os.replace(t,p)
