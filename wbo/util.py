import hashlib,json,os
from pathlib import Path

def sha256_file(p):
    digest=hashlib.sha256()
    with p.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1048576),b""):
            digest.update(chunk)
    return digest.hexdigest()

def atomic_write_text(path,content):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+".tmp")
    with temp.open("w",encoding="utf-8",newline="\n") as handle:
        handle.write(content);handle.flush();os.fsync(handle.fileno())
    os.replace(temp,path)

def write_json(path,value):
    import json
    atomic_write_text(path,json.dumps(value,ensure_ascii=False,indent=2)+"\n")
