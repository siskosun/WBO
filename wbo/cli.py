import argparse,json,sys
from pathlib import Path
from .workspace import init,resolve,builtin
from .manifest import scan
from .search import search
from .validate import check
from .workflow import load,validate as validate_workflow

def main(argv=None):
 p=argparse.ArgumentParser(prog="wbo");p.add_argument("--version",action="version",version="WBO 0.1.0");s=p.add_subparsers(dest="cmd",required=True)
 x=s.add_parser("init");x.add_argument("path")
 for n in ("status","scan","validate","skills","workflows"):
  x=s.add_parser(n);x.add_argument("-w","--workspace")
 x=s.choices["validate"];x.add_argument("--check-secrets",action="store_true")
 x=s.choices["search"] if "search" in s.choices else s.add_parser("search");x.add_argument("query");x.add_argument("-w","--workspace");x.add_argument("--top",type=int,default=10)
 x=s.choices["workflows"];x.add_argument("--validate",action="store_true")
 a=p.parse_args(argv)
 try:
  if a.cmd=="init":r=init(a.path);code=0
  else:
   w=resolve(getattr(a,"workspace",None));code=0
   if a.cmd=="scan":r=scan(w)
   elif a.cmd=="status":r={"workspace":str(w),"skills":len(list((w/"skills").glob("*/SKILL.md"))),"knowledge_files":len(list((w/"knowledge").rglob("*.md"))),"workflows":len(list((w/"workflows").rglob("*.yaml")))}
   elif a.cmd=="skills":r=[str(x.parent.relative_to(w)) for x in (w/"skills").glob("*/SKILL.md")]
   elif a.cmd=="search":r=search(w,a.query,a.top)
   elif a.cmd=="validate":r=check(w,a.check_secrets);code=0 if r["ok"] else 1
   else:
    r=[];errors=[]
    for f in list((w/"workflows").rglob("*.yaml"))+list((w/"workflows").rglob("*.yml")):
     try:
      data=load(f);errs=validate_workflow(data,w);r.append({"path":str(f.relative_to(w)),"id":data.get("id"),"ok":not errs});errors.extend({"path":str(f.relative_to(w)),"message":e} for e in errs)
     except Exception as e:errors.append({"path":str(f.relative_to(w)),"message":str(e)})
    if a.validate:r={"ok":not errors,"items":r,"errors":errors};code=0 if not errors else 1
  print(json.dumps(r,ensure_ascii=False,indent=2));return code
 except Exception as e:print(f"wbo: {e}",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
