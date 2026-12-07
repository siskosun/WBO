import re
from pathlib import Path
import yaml
from .workflow import load,validate
FM=re.compile(r"\A---\s*\n(.*?)\n---\s*\n",re.S)
SECRET=[(re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),"private key"),(re.compile(r"\bAKIA[0-9A-Z]{16}\b"),"AWS key"),(re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),"API token pattern")]
def check(w,secrets=False):
 errors=[]
 for p in (w/"skills").glob("*/SKILL.md"):
  m=FM.match(p.read_text(encoding="utf-8",errors="replace"))
  if not m:errors.append({"path":str(p.relative_to(w)),"message":"missing frontmatter"});continue
  try:d=yaml.safe_load(m.group(1)) or {}
  except yaml.YAMLError as e:errors.append({"path":str(p.relative_to(w)),"message":str(e)});continue
  for k in ("name","description"):
   if not d.get(k):errors.append({"path":str(p.relative_to(w)),"message":"missing "+k})
  if d.get("name") and d["name"]!=p.parent.name:errors.append({"path":str(p.relative_to(w)),"message":"name must match directory"})
 for p in list((w/"workflows").rglob("*.yaml"))+list((w/"workflows").rglob("*.yml")):
  try:errors.extend({"path":str(p.relative_to(w)),"message":e} for e in validate(load(p),w))
  except Exception as e:errors.append({"path":str(p.relative_to(w)),"message":str(e)})
 if secrets:
  for folder in ("knowledge","skills","workflows","templates"):
   for p in (w/folder).rglob("*"):
    if p.is_file() and not p.is_symlink() and p.stat().st_size<2000000:
     try:text=p.read_text(encoding="utf-8")
     except UnicodeDecodeError:continue
     for pat,label in SECRET:
      if pat.search(text):errors.append({"path":str(p.relative_to(w)),"message":"possible "+label})
 return {"ok":not errors,"errors":errors,"error_count":len(errors)}
