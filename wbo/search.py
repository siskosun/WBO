import math,re
from collections import Counter
WORD=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]*")
def tokenize(text):
 out=[]
 for m in WORD.finditer(text.lower()):
  v=m.group().strip("._:/+-")
  if v:out.append(v)
 for run in re.findall(r"[\u3400-\u9fff]+",text):out.extend([run] if len(run)==1 else [run[i:i+2] for i in range(len(run)-1)])
 return out
def search(w,query,top=10):
 docs=[]
 for folder in ("knowledge","skills","workflows","templates"):
  for p in (w/folder).rglob("*.md"):
   if p.is_file() and not p.is_symlink():
    text=p.read_text(encoding="utf-8",errors="replace");terms=tokenize(text)
    if terms:docs.append((p,text,terms))
 q=tokenize(query)
 if not docs or not q:return []
 n=len(docs);avg=sum(len(d[2]) for d in docs)/n;df=Counter();freq=[]
 for _,_,terms in docs:c=Counter(terms);freq.append(c);df.update(c.keys())
 out=[]
 for (p,text,terms),c in zip(docs,freq):
  score=0
  for t in q:
   tf=c[t]
   if tf:score+=math.log(1+(n-df[t]+.5)/(df[t]+.5))*tf*2.5/(tf+1.5*(.25+.75*len(terms)/max(avg,1)))
  if p.stem.lower() in query.lower():score*=1.5
  if score:out.append({"path":p.relative_to(w).as_posix(),"title":p.stem,"score":round(score,5),"snippet":next((x.strip()[:220] for x in text.splitlines() if set(tokenize(x))&set(q)), "")})
 return sorted(out,key=lambda x:(-x["score"],x["path"]))[:max(1,top)]
