from __future__ import annotations

import hashlib
import difflib
import re
import json
import os
import re
from pathlib import Path

from .util import safe_path, sha256_file, write_json, file_lock

def registry_path(workspace):
    return safe_path(workspace, "manifests/source-registry.json")

def load_registry(workspace):
    path=registry_path(workspace)
    if not path.exists():
        return {"schema_version":1,"sources":[]}
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or data.get("schema_version")!=1 or not isinstance(data.get("sources"),list):
        raise ValueError("Invalid source registry")
    seen=set()
    for source in data["sources"]:
        if not isinstance(source,dict) or not re.fullmatch(r"src-[0-9a-f]{32}",str(source.get("source_id",""))) or source["source_id"] in seen:
            raise ValueError("Invalid or duplicate source ID")
        seen.add(source["source_id"])
        versions=source.get("versions")
        if not isinstance(versions,list) or any(not isinstance(v,dict) or not re.fullmatch(r"[0-9a-f]{64}",str(v.get("sha256",""))) for v in versions):
            raise ValueError("Invalid source versions")
        hashes=[v["sha256"] for v in versions]
        if len(hashes)!=len(set(hashes)) or source.get("latest_version") not in hashes:
            raise ValueError("Invalid source version registry")
    return data

def save_registry(workspace,registry):
    write_json(registry_path(workspace),registry)

def find_source(registry,source_id):
    return next((s for s in registry["sources"] if s["source_id"]==source_id),None)

def find_version(source,digest):
    return next((v for v in source["versions"] if v["sha256"]==digest),None)

def lookup_path(registry,relative):
    relative=str(relative).replace("\\","/").lstrip("/")
    for source in registry["sources"]:
        for version in source["versions"]:
            if version["original_path"]==relative or relative in version.get("raw_sha256",{}):
                return source,version
    return None

def identify(workspace,original,registry,version_of=None):
    try:relative=original.relative_to(workspace).as_posix()
    except ValueError:relative=None
    match=lookup_path(registry,relative) if relative else None
    if match:
        source,version=match
        if relative!=version["original_path"]:
            raise ValueError("Raw extraction is not an original source")
        if version_of and source["source_id"]!=version_of:
            raise ValueError("The input is already registered under a different source ID")
        return source["source_id"],source["identity_sha256"],source["display_name"],version
    if relative and relative.startswith("raw/"):
        raise ValueError("Raw extraction is not an original source")
    if version_of:
        source=find_source(registry,version_of)
        if not source:
            raise ValueError(f"Unknown source ID for --version-of: {version_of}")
        return source["source_id"],source["identity_sha256"],source["display_name"],None
    identity="workspace:"+relative if relative is not None else "external:"+os.path.normcase(str(original))
    digest=hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return "src-"+digest[:32],digest,original.name,None

def _small_text(path):
    if path.suffix.lower() not in {".md",".txt",".csv"} or not path.is_file() or path.stat().st_size>32768:
        return None
    try:
        text=path.read_text(encoding="utf-8-sig")
    except (UnicodeError,OSError):
        return None
    text=re.sub(r"\\s+"," ",text).casefold().strip()
    return text if len(text)>=50 else None

def possible_source_matches(workspace,registry,source_id,digest,original):
    filename=Path(original).name.casefold()
    incoming=_small_text(Path(original))
    matches=[]
    for source in registry["sources"]:
        if source["source_id"]==source_id:
            continue
        reasons=[]
        versions=source.get("versions",[])
        if any(v.get("sha256")==digest for v in versions):
            reasons.append("same_sha256")
        names=[source.get("display_name","")]+[Path(p.split(":",1)[-1]).name for p in source.get("observed_paths",[])]
        if any(str(name).casefold()==filename for name in names if name):
            reasons.append("same_filename")
        if incoming and not reasons:
            latest=next((v for v in versions if v.get("sha256")==source.get("latest_version")),None)
            if latest:
                try:archived=safe_path(workspace,latest["original_path"])
                except ValueError:archived=None
                existing=_small_text(archived) if archived else None
                if existing and difflib.SequenceMatcher(None,incoming,existing).ratio()>=0.90:
                    reasons.append("similar_text_90pct")
        if reasons:
            matches.append({"source_id":source["source_id"],"display_name":source.get("display_name",""),
                            "latest_version":source.get("latest_version"),"match_reasons":reasons,
                            "note":"Possible same source; not merged automatically."})
    return matches

def hash_cache_path(workspace):
    return safe_path(workspace,".wbo/source-hash-cache.json")

def load_hash_cache(workspace):
    path=hash_cache_path(workspace)
    if not path.exists():return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):raise ValueError("Invalid source hash cache")
    return data

def verify_version(workspace,version,deep=True,cache=None):
    paths={version["original_path"]:version["sha256"],**version.get("raw_sha256",{})}
    errors=[]
    for relative,expected in paths.items():
        try:
            path=safe_path(workspace,relative)
            if not path.is_file():
                errors.append(f"Missing source version file: {relative}")
                continue
            stat=path.stat()
            cached=(cache or {}).get(relative)
            if not deep and cached and cached.get("sha256")==expected and cached.get("size_bytes")==stat.st_size and cached.get("mtime_ns")==stat.st_mtime_ns:
                continue
            actual=sha256_file(path)
            if actual!=expected:
                errors.append(f"Source version hash mismatch: {relative}")
            elif not deep and cache is not None:
                cache[relative]={"sha256":expected,"size_bytes":stat.st_size,"mtime_ns":stat.st_mtime_ns}
        except (OSError,ValueError) as exc:
            errors.append(f"Unsafe source version path {relative}: {exc}")
    return errors

def verify_registry(workspace,registry,deep=False):
    errors=[]
    if deep:
        for source in registry["sources"]:
            for version in source["versions"]:
                errors.extend(verify_version(workspace,version,deep=True))
        return errors
    cache_path=hash_cache_path(workspace)
    with file_lock(cache_path):
        cache=load_hash_cache(workspace)
        for source in registry["sources"]:
            for version in source["versions"]:
                errors.extend(verify_version(workspace,version,deep=False,cache=cache))
        write_json(cache_path,cache)
    return errors

def reference(source,version):
    return {"id":source["source_id"],"version":version["sha256"],
            "resource":"/"+version["original_path"],
            "raw_resource":"/"+version["raw_path"] if version.get("raw_path") else None,
            "title":source["display_name"]}

def verify_reference(registry,ref):
    source=find_source(registry,ref.get("id"))
    if not source or not ref.get("version"):
        return None,["Unregistered or legacy source reference; ingest and review before treating as versioned evidence"]
    version=find_version(source,ref["version"])
    if not version:return source,["Referenced source version is not registered"]
    errors=[]
    if ref.get("resource")!="/"+version["original_path"]:errors.append("Source resource does not match registered version")
    raw=ref.get("raw_resource")
    if raw is not None and (not isinstance(raw,str) or raw.lstrip("/") not in version.get("raw_sha256",{})):
        errors.append("Raw resource does not match registered version")
    return source,errors
