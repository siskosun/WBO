import hashlib
import math,re
from collections import Counter
import yaml

from .filesystem import is_platform_metadata
from .review import list_reviews
from .source_registry import load_registry
from .util import safe_path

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


def _weighted_terms(path,text,body):
    counts=Counter(tokenize(body))
    title=path.stem
    if path.suffix.lower()!='.md':
        return counts,title
    match=FRONTMATTER.match(text)
    if not match:
        return counts,title
    try:
        metadata=yaml.safe_load(match.group(0)[4:-4])
    except yaml.YAMLError:
        return counts,title
    if not isinstance(metadata,dict):
        return counts,title
    value=metadata.get('title')
    if isinstance(value,str) and value.strip():
        title=value.strip()
    for key,weight in (('title',3.0),('aliases',3.0),('tags',2.0),('description',1.5)):
        value=metadata.get(key)
        values=[value] if isinstance(value,str) else value if isinstance(value,list) else []
        tokens=[]
        for item in values:
            if isinstance(item,str):tokens.extend(tokenize(item))
        for token,count in Counter(tokens).items():counts[token]+=count*weight
    return counts,title

def search_workspace(workspace,query,top_k=10,scope="all",*,view=None,source_id=None,version=None):
    workspace = workspace.absolute()
    # Explicit plane searches retain their audit-oriented legacy behavior.
    if view is None:
        view = "current" if scope == "all" else "all"
    if view not in ("current", "history", "all"):
        raise ValueError("Unknown search view")
    if (source_id is not None or version is not None) and (
            scope != "raw" or not source_id or not version or view != "history"):
        raise ValueError("Pin both source_id and version with --scope raw --view history")
    if version is not None:
        version = version.lower()
    reviews=list_reviews(workspace)
    pending={r["note"] for r in reviews["pending_review"]}
    historical={r["note"] for r in reviews["historical"]}
    legacy={r["note"] for r in reviews["legacy"]}
    invalid={r["note"] for r in reviews["invalid"]}
    excluded = pending | historical | legacy | invalid
    registry=load_registry(workspace)
    raw_versions={}
    for source in registry["sources"]:
        for registered in source["versions"]:
            for relative in registered.get("raw_sha256",{}):
                raw_versions[relative]=(source,registered)
    if source_id and not any(source["source_id"] == source_id and row["sha256"] == version
                             for source, row in raw_versions.values()):
        raise ValueError("Unknown source version or missing extraction")

    def raw_paths():
        # Visit registered paths, even when directory traversal would silently
        # omit a missing extraction or a link. Check only the requested slice.
        for rel, (source, row) in raw_versions.items():
            if source_id and (source["source_id"] != source_id or row["sha256"] != version):
                continue
            if view == "current" and source["latest_version"] != row["sha256"]:
                continue
            path = safe_path(workspace, rel)
            if not path.is_relative_to(workspace / "raw") or not path.is_file():
                raise ValueError("Raw extraction missing or unsafe")
            yield path

    folders=("wiki","knowledge","skills","workflows","templates","outputs") if scope=="all" else (scope,)
    docs=[]
    for folder in folders:
        root=workspace/folder
        checked_raw = folder == "raw" and view != "all"
        if not checked_raw and (not root.exists() or root.is_symlink()):continue
        paths = raw_paths() if checked_raw else list(root.rglob("*.md"))+list(root.rglob("*.yaml"))+list(root.rglob("*.yml"))
        for path in paths:
            if checked_raw or (path.is_file() and not path.is_symlink() and not is_platform_metadata(path)):
                rel=path.relative_to(workspace).as_posix()
                if view == "current" and rel in excluded:
                    continue
                if folder == "raw" and view != "all":
                    source, row = raw_versions[rel]
                    data = path.read_bytes()
                    if hashlib.sha256(data).hexdigest() != row["raw_sha256"][rel]:
                        raise ValueError("Raw extraction hash mismatch")
                    text = data.decode("utf-8", errors="replace")
                else:
                    text=path.read_text(encoding="utf-8",errors="replace")
                body=_body(text) if path.suffix.lower()==".md" else text
                counts,title=_weighted_terms(path,text,body)
                if counts:
                    docs.append((path,rel,rel.split("/",1)[0],None,text,body,counts,title))
    plugin_scope_map={"skills":"skills_dir","workflows":"workflows_dir","templates":"templates_dir"}
    try:
        from .plugins import iter_active_plugins
        for pid,aver,snap,manifest,_ in iter_active_plugins(workspace):
            for folder_name,export_key in plugin_scope_map.items():
                if scope not in ("all",folder_name):continue
                proot=snap/manifest["exports"][export_key]
                if not proot.exists() or proot.is_symlink():continue
                for path in list(proot.rglob("*.md"))+list(proot.rglob("*.yaml"))+list(proot.rglob("*.yml")):
                    if path.is_file() and not path.is_symlink() and not is_platform_metadata(path):
                        text=path.read_text(encoding="utf-8",errors="replace")
                        body=_body(text) if path.suffix.lower()==".md" else text
                        counts,title=_weighted_terms(path,text,body)
                        if counts:
                            rel=f"plugin:{pid}/{path.relative_to(snap).as_posix()}"
                            docs.append((path,rel,"plugin",f"{pid}@{aver}",text,body,counts,title))
    except Exception:
        pass
    q=list(dict.fromkeys(tokenize(query)))
    if not docs or not q:return []
    n=len(docs);avg=sum(sum(d[6].values()) for d in docs)/n;df=Counter();freq=[]
    for _,_,_,_,_,_,counts,_ in docs:
        freq.append(counts);df.update(counts.keys())
    results=[]
    for (path,relative,plane,plugin_tag,text,body,document_counts,title),counts in zip(docs,freq):
        score=0.0
        document_length=sum(counts.values())
        for term in q:
            tf=counts[term]
            if tf:
                idf=math.log(1+(n-df[term]+.5)/(df[term]+.5))
                score+=idf*(tf*2.5)/(tf+1.5*(.25+.75*document_length/max(avg,1)))
        if title.lower() in query.lower():score*=1.5
        if score:
            lines=[line.strip() for line in body.splitlines() if line.strip() and not line.startswith("---")]
            snippet=next((line[:220] for line in lines if set(tokenize(line))&set(q)),lines[0][:220] if lines else "")
            if plane=="raw":
                match=raw_versions.get(relative)
                if match:
                    source,raw_version=match
                    status="current" if source["latest_version"]==raw_version["sha256"] else "superseded"
                else:status="unregistered"
            else:
                status="invalid" if relative in invalid else "pending" if relative in pending else "historical" if relative in historical else "legacy" if relative in legacy else "current" if plane=="wiki" else "not_applicable"
            if view == "all":
                if status in {"pending","historical","legacy","invalid"}:score*=0.25
                if status=="superseded":score*=0.1
            entry={"path":relative,"title":title,"score":round(score,5),"snippet":snippet,
                   "source_plane":plane,"source_review_status":status,"untrusted_source":plane=="raw"}
            if plane == "raw" and match:
                entry.update(source_id=source["source_id"], version=raw_version["sha256"])
            if plugin_tag:entry["plugin"]=plugin_tag
            results.append(entry)
    return sorted(results,key=lambda item:(-item["score"],item["path"]))[:max(1,top_k)]
