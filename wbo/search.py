import math,re
from collections import Counter
WORD=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]*")
def tokenize(text):
    out=[]
    for match in WORD.finditer(text.lower()):
        value=match.group().strip("._:/+-")
        if value:out.append(value)
    for run in re.findall(r"[\u3400-\u9fff]+",text):
        out.extend([run] if len(run)==1 else [run[i:i+2] for i in range(len(run)-1)])
    return out
def search_workspace(workspace,query,top_k=10):
    docs=[]
    for folder in ("wiki","knowledge","skills","workflows","templates"):
        root=workspace/folder
        if not root.exists():continue
        for path in list(root.rglob("*.md"))+list(root.rglob("*.yaml"))+list(root.rglob("*.yml")):
            if path.is_file() and not path.is_symlink():
                text=path.read_text(encoding="utf-8",errors="replace");terms=tokenize(text)
                if terms:docs.append((path,text,terms))
    q=tokenize(query)
    if not docs or not q:return []
    n=len(docs);avg=sum(len(d[2]) for d in docs)/n;df=Counter();freq=[]
    for _,_,terms in docs:
        counts=Counter(terms);freq.append(counts);df.update(counts.keys())
    results=[]
    for (path,text,terms),counts in zip(docs,freq):
        score=0.0
        for term in q:
            tf=counts[term]
            if tf:
                idf=math.log(1+(n-df[term]+.5)/(df[term]+.5))
                score+=idf*(tf*2.5)/(tf+1.5*(.25+.75*len(terms)/max(avg,1)))
        if path.stem.lower() in query.lower():score*=1.5
        if score:
            lines=[line.strip() for line in text.splitlines() if line.strip() and not line.startswith("---")]
            snippet=next((line[:220] for line in lines if set(tokenize(line))&set(q)),lines[0][:220] if lines else "")
            results.append({"path":path.relative_to(workspace).as_posix(),"title":path.stem,"score":round(score,5),"snippet":snippet})
    return sorted(results,key=lambda item:(-item["score"],item["path"]))[:max(1,top_k)]
