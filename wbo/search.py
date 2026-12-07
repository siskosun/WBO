import math,re
from collections import Counter

from .review import list_reviews
from .source_registry import load_registry

WORD=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]*")
FRONTMATTER=re.compile(r"\A---\s*\n.*?\n---[ \t]*(?:\n|$)",re.S)

def tokenize(text):
    out=[]
    for match in WORD.finditer(text.lower()):
        value=match.group().strip("._:/+-")
        if value:out.append(value)
    for run in re.findall(r"[\u3400-\u9fff]+",text):
        out.extend([run] if len(run)==1 else [run[i:i+2] for i in range(len(run)-1)])
    return out

def _body(text):
    match=FRONTMATTER.match(text)
    return text[match.end():] if match else text

def search_workspace(workspace,query,top_k=10,scope="all"):
    reviews=list_reviews(workspace)
    pending={r["note"] for r in reviews["pending_review"]}
    historical={r["note"] for r in reviews["historical"]}
    legacy={r["note"] for r in reviews["legacy"]}
    invalid={r["note"] for r in reviews["invalid"]}
    registry=load_registry(workspace)
    raw_versions={}
    for source in registry["sources"]:
        for version in source["versions"]:
            for relative in version.get("raw_sha256",{}):
                raw_versions[relative]=(source,version)
    folders=("wiki","knowledge","skills","workflows","templates","outputs") if scope=="all" else (scope,)
    docs=[]
    for folder in folders:
        root=workspace/folder
        if not root.exists() or root.is_symlink():continue
        for path in list(root.rglob("*.md"))+list(root.rglob("*.yaml"))+list(root.rglob("*.yml")):
            if path.is_file() and not path.is_symlink():
                text=path.read_text(encoding="utf-8",errors="replace")
                body=_body(text) if path.suffix.lower()==".md" else text
                terms=tokenize(body)
                if terms:docs.append((path,text,body,terms))
    q=list(dict.fromkeys(tokenize(query)))
    if not docs or not q:return []
    n=len(docs);avg=sum(len(d[3]) for d in docs)/n;df=Counter();freq=[]
    for _,_,_,terms in docs:
        counts=Counter(terms);freq.append(counts);df.update(counts.keys())
    results=[]
    for (path,text,body,terms),counts in zip(docs,freq):
        score=0.0
        for term in q:
            tf=counts[term]
            if tf:
                idf=math.log(1+(n-df[term]+.5)/(df[term]+.5))
                score+=idf*(tf*2.5)/(tf+1.5*(.25+.75*len(terms)/max(avg,1)))
        if path.stem.lower() in query.lower():score*=1.5
        if score:
            lines=[line.strip() for line in body.splitlines() if line.strip() and not line.startswith("---")]
            snippet=next((line[:220] for line in lines if set(tokenize(line))&set(q)),lines[0][:220] if lines else "")
            relative=path.relative_to(workspace).as_posix()
            plane=relative.split("/",1)[0]
            if plane=="raw":
                match=raw_versions.get(relative)
                if match:
                    source,version=match
                    status="current" if source["latest_version"]==version["sha256"] else "superseded"
                else:status="unregistered"
            else:
                status="invalid" if relative in invalid else "pending" if relative in pending else "historical" if relative in historical else "legacy" if relative in legacy else "current" if plane=="wiki" else "not_applicable"
            if status in {"pending","historical","legacy","invalid"}:score*=0.25
            if status=="superseded":score*=0.1
            results.append({"path":relative,"title":path.stem,"score":round(score,5),"snippet":snippet,
                            "source_plane":plane,"source_review_status":status,"untrusted_source":plane=="raw"})
    return sorted(results,key=lambda item:(-item["score"],item["path"]))[:max(1,top_k)]
