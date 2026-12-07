import argparse,json,sys
from pathlib import Path
from .workspace import init,resolve
from .manifest import scan
def main(argv=None):
 p=argparse.ArgumentParser(prog="wbo");p.add_argument("--version",action="version",version="WBO 0.1.0");s=p.add_subparsers(dest="cmd",required=True)
 x=s.add_parser("init");x.add_argument("path")
 for n in ("status","scan","validate","skills"):
  x=s.add_parser(n);x.add_argument("-w","--workspace")
 a=p.parse_args(argv)
 try:
  if a.cmd=="init":r=init(a.path)
  else:
   w=resolve(a.workspace)
   if a.cmd=="scan":r=scan(w)
   elif a.cmd=="status":r={"workspace":str(w),"skills":len(list((w/"skills").glob("*/SKILL.md"))),"knowledge_files":len(list((w/"knowledge").rglob("*.md"))),"workflows":len(list((w/"workflows").rglob("*.yaml")))}
   elif a.cmd=="skills":r=[str(x.parent.relative_to(w)) for x in (w/"skills").glob("*/SKILL.md")]
   else:r={"ok":True,"note":"Use Agent Skills validation and review workflow definitions before execution."}
  print(json.dumps(r,ensure_ascii=False,indent=2));return 0
 except Exception as e:print(f"wbo: {e}",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
