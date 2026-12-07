import os,shutil,json
from pathlib import Path
from .util import write_json
DIRS=("inbox","materials","knowledge/sources","knowledge/entities","knowledge/concepts","knowledge/methods","knowledge/decisions","skills","workflows","templates","outputs","manifests","logs")
def builtin():return Path(__file__).resolve().parents[1]/"skills"
def init(path):
 p=Path(path).expanduser().resolve();p.mkdir(parents=True,exist_ok=True);created=[];installed=[]
 for d in DIRS:
  q=p/d
  if not q.exists():q.mkdir(parents=True);created.append(d+"/")
 defaults={"purpose.md":"# Workspace Purpose\nDescribe scope and boundaries. Preserve originals; distinguish facts, calculations, inferences, unknowns.\n","index.md":"# Knowledge Index\nAdd durable entry points here.\n","log.md":"# Change Log\nAppend entries; preserve history.\n",".gitignore":"inbox/\nmaterials/\noutputs/\n*.csv\n*.xlsx\n*.pdf\n.env\n"}
 for n,c in defaults.items():
  q=p/n
  if not q.exists():q.write_text(c,encoding="utf-8");created.append(n)
 cfg=p/".wbo/config.json"
 if not cfg.exists():write_json(cfg,{"schema_version":1,"workspace_name":p.name,"source_roots":["inbox","materials"]});created.append(".wbo/config.json")
 for s in builtin().iterdir():
  if s.is_dir() and (s/"SKILL.md").exists() and not (p/"skills"/s.name).exists():shutil.copytree(s,p/"skills"/s.name);installed.append(s.name)
 return {"workspace":str(p),"created":created,"installed_skills":installed}
def resolve(path=None):
 p=Path(path or os.environ.get("WBO_WORKSPACE") or Path.cwd()).expanduser().resolve()
 if not (p/".wbo/config.json").is_file():raise ValueError(f"Not a WBO workspace: {p}")
 return p
