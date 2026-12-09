from __future__ import annotations

import hashlib
import re
import sys
from datetime import datetime,timezone

import yaml

from .filesystem import is_platform_metadata
from .source_registry import find_source,find_version,load_registry,reference,registry_path,verify_version
from .util import atomic_write_text,file_lock,safe_path

FM=re.compile(r"\A---\s*\n(.*?)\n---[ \t]*(?:\n|$)",re.S)

def read_note(path):
    text=path.read_text(encoding="utf-8")
    match=FM.match(text)
    if not match:return None,text
    data=yaml.safe_load(match.group(1))
    if not isinstance(data,dict):raise ValueError("Knowledge frontmatter must be a mapping")
    return data,text[match.end():]

def _body_hash(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()

def reference_review_state(source, version, reviews, body):
    """Return current, acknowledged historical, or pending for one reference."""
    latest = source["latest_version"]
    if version == latest:
        return "current"
    if not isinstance(reviews, list):
        reviews = []
    acknowledged = any(
        isinstance(review, dict)
        and review.get("source_id") == source["source_id"]
        and review.get("from_version") == version
        and review.get("reviewed_against") == latest
        and review.get("disposition") == "historical"
        and review.get("note_body_sha256") == _body_hash(body)
        for review in reviews
    )
    return "historical_acknowledged" if acknowledged else "pending_review"


def list_reviews(workspace):
    registry=load_registry(workspace)
    indexed={s["source_id"]:s for s in registry["sources"]}
    pending=[];historical=[];legacy=[];invalid=[];summaries=set()
    for path in sorted(safe_path(workspace,"wiki").rglob("*.md")):
        if path.is_symlink() or not path.is_file() or is_platform_metadata(path):continue
        try:
            safe_path(workspace,path)
            data,body=read_note(path)
        except (ValueError,yaml.YAMLError,UnicodeError):continue
        if not data:continue
        relative=path.relative_to(workspace).as_posix()
        refs=data.get("sources",[])
        if not isinstance(refs,list):continue
        for ref in refs:
            if not isinstance(ref,dict):continue
            source=indexed.get(ref.get("id"));version=ref.get("version")
            if not version:
                legacy.append({"note":relative,"source_id":ref.get("id"),"reason":"legacy_unversioned"})
                continue
            if not source or not find_version(source,version):
                invalid.append({"note":relative,"source_id":ref.get("id"),"referenced_version":version})
                continue
            if data.get("type")=="source-summary":summaries.add((source["source_id"],version))
            latest=source["latest_version"]
            if version==latest:continue
            affected_claims=[]
            claims=data.get('claims',[])
            if isinstance(claims,list):
                for claim in claims:
                    if not isinstance(claim,dict):continue
                    evidence=claim.get('evidence',[])
                    if isinstance(evidence,list) and any(isinstance(item,dict) and item.get('source_id')==source['source_id'] and item.get('version')==version for item in evidence):
                        affected_claims.append({'id':claim.get('id'),'statement':claim.get('statement')})
            event={"note":relative,"source_id":source["source_id"],"referenced_version":version,"latest_version":latest,"affected_claims":affected_claims}
            state=reference_review_state(source,version,data.get("source_reviews",[]),body)
            (historical if state=="historical_acknowledged" else pending).append(event)
    missing=[{"source_id":s["source_id"],"version":s["latest_version"],"display_name":s["display_name"]} for s in registry["sources"] if (s["source_id"],s["latest_version"]) not in summaries]
    stale_checks=[]
    for folder in ("report-checks","outputs"):
        root=safe_path(workspace,folder)
        if not root.exists() or root.is_symlink():continue
        for manifest_path in sorted(list(root.rglob("*.numeric.yaml"))+list(root.rglob("*.numeric.yml"))):
            if manifest_path.is_symlink() or not manifest_path.is_file() or is_platform_metadata(manifest_path):continue
            try:
                safe_path(workspace,manifest_path)
                manifest=yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
            except (ValueError,yaml.YAMLError,UnicodeError,OSError):
                continue
            if not isinstance(manifest,dict) or not isinstance(manifest.get("sources"),dict):continue
            rep=manifest.get("report")
            report_rel=rep.get("path") if isinstance(rep,dict) else rep if isinstance(rep,str) else None
            rel_manifest=manifest_path.relative_to(workspace).as_posix()
            for alias,cfg in manifest["sources"].items():
                if not isinstance(cfg,dict):continue
                sid=cfg.get("source_id");ver=cfg.get("version")
                if not isinstance(sid,str) or not isinstance(ver,str):continue
                src=indexed.get(sid);ver_low=ver.lower()
                if not src or not find_version(src,ver_low):continue
                if ver_low!=src["latest_version"]:
                    stale_checks.append({
                        "manifest":rel_manifest,
                        "report":report_rel,
                        "source_alias":alias,
                        "source_id":sid,
                        "referenced_version":ver_low,
                        "latest_version":src["latest_version"],
                    })
    return {"pending_review":pending,"historical":historical,"legacy":legacy,"invalid":invalid,"missing_source_summary":missing,"stale_report_checks":stale_checks,
            "summary":{"pending_review":len(pending),"historical":len(historical),"legacy":len(legacy),"invalid":len(invalid),"missing_source_summary":len(missing),"stale_report_checks":len(stale_checks)}}

def resolve_review(workspace,note,source_id,disposition,actor):
    if disposition not in {"historical","revised"}:raise ValueError("Choose historical or revised")
    if not actor.strip():raise ValueError("Human actor is required")
    if not sys.stdin.isatty():raise ValueError("Review resolution requires an interactive human terminal")
    path=safe_path(workspace,note);wiki=safe_path(workspace,"wiki")
    if not path.is_relative_to(wiki) or path.suffix.lower()!=".md" or not path.is_file():
        raise ValueError("Review target must be a knowledge note under wiki/")
    with file_lock(registry_path(workspace)):
        registry=load_registry(workspace);source=find_source(registry,source_id)
        if not source:raise ValueError("Unknown source ID")
        data,body=read_note(path)
        if not data:raise ValueError("Note has no frontmatter")
        original=path.read_bytes()
        refs=[r for r in data.get("sources",[]) if isinstance(r,dict) and r.get("id")==source_id and r.get("version")!=source["latest_version"]]
        if len(refs)!=1:raise ValueError("Expected exactly one older reference for this source")
        ref=refs[0];old=find_version(source,ref.get("version"));latest=find_version(source,source["latest_version"])
        if not old or not latest:raise ValueError("Unregistered source version")
        errors=verify_version(workspace,old)+verify_version(workspace,latest)
        if errors:raise ValueError("; ".join(errors))
        print(f"Note: {path.relative_to(workspace)}\nOld: {old['original_path']}\nLatest: {latest['original_path']}\nDisposition: {disposition}",file=sys.stderr)
        print("For revised, confirm that the claims have actually been reviewed and revised as needed. For historical, retain the exact old reference.",file=sys.stderr)
        challenge=f"REVIEW {source_id[-8:]} {disposition}"
        print(f"Human: type '{challenge}' to confirm: ",file=sys.stderr,end="",flush=True)
        if input().strip()!=challenge:
            raise ValueError("Review not recorded")
        if path.read_bytes()!=original:raise ValueError("Note changed while review was being confirmed")
        event={"source_id":source_id,"from_version":old["sha256"],"reviewed_against":latest["sha256"],
               "disposition":disposition,"actor":actor,"reviewed_at":datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
               "note_body_sha256":_body_hash(body),"previous_reference":dict(ref)}
        if disposition=="revised":
            ref.clear();ref.update(reference(source,latest))
        data.setdefault("source_reviews",[]).append(event)
        atomic_write_text(path,"---\n"+yaml.safe_dump(data,allow_unicode=True,sort_keys=False).strip()+"\n---\n"+body)
    return {"status":"reviewed","note":path.relative_to(workspace).as_posix(),**event}
