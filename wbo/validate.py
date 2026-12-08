import re
from datetime import date
from urllib.parse import unquote
from .assets import _tree_hashes
from .filesystem import is_platform_metadata
from .workflow import list_workflows
from .source_registry import load_registry,verify_registry,verify_reference,find_source,find_version
from .review import list_reviews
import yaml
from . import __version__
from .workspace import builtin_skills
from .util import sha256_file,safe_path
WIKILINK=re.compile(r"\[\[[^\]]+\]\]")
FENCED_BACKTICKS=re.compile(r"(?ms)^\x60{3,}.*?^\x60{3,}[ \t]*$")
FENCED_TILDES=re.compile(r"(?ms)^~~~.*?^~~~[ \t]*$")
FM=re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|$)",re.S)
LINK=re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
SECRET=[(re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),"private key"),(re.compile(r"\bAKIA[0-9A-Z]{16}\b"),"AWS key"),(re.compile(r"(?i)\b(?:password|passwd|client_secret|access_token)\s*[:=]\s*['\"]?[^\s'\"\n]{8,}"),"credential assignment")]
def _frontmatter(path):
    text=path.read_text(encoding="utf-8",errors="replace");match=FM.match(text)
    if not match:return None,"missing YAML frontmatter"
    try:data=yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:return None,f"invalid YAML: {exc}"
    return (data,None) if isinstance(data,dict) else (None,"frontmatter must be a mapping")
def _version_tuple(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)*',value):
        raise ValueError('version must contain dot-separated integers')
    return tuple(int(part) for part in value.split('.'))

def _skill_drift(workspace):
    builtin=builtin_skills();installed=workspace/'skills';warnings=[]
    for source in sorted(builtin.iterdir()):
        if not source.is_dir() or not (source/'SKILL.md').is_file():continue
        target=installed/source.name
        if not target.is_dir():
            warnings.append({'path':f'skills/{source.name}','message':'Built-in Skill is missing; run wbo skills update'})
            continue
        if _tree_hashes(source)!=_tree_hashes(target):
            warnings.append({'path':f'skills/{source.name}','message':'Built-in Skill differs from the installed package; run wbo skills check/update and wbo skills export --sync'})
    return warnings
def _normalized_locator(value):
    return re.sub(r'\s+',' ',value).strip()

def _validate_claims(workspace,path,data,registry,claims_by_id,supersedes,errors):
    claims=data.get('claims')
    if claims is None:return
    relative=path.relative_to(workspace).as_posix()
    if not isinstance(claims,list):
        errors.append({'path':relative,'message':'claims must be a list'});return
    refs=data.get('sources',[]);refs=refs if isinstance(refs,list) else []
    normalized_refs={(r.get('id'),r.get('version')) for r in refs if isinstance(r,dict) and isinstance(r.get('id'),str) and isinstance(r.get('version'),str)}
    for index,claim in enumerate(claims,1):
        label='claim {}'.format(index)
        if not isinstance(claim,dict):errors.append({'path':relative,'message':label+' must be a mapping'});continue
        ident=claim.get('id');statement=claim.get('statement');status=claim.get('status')
        if not isinstance(ident,str) or not ident.strip():errors.append({'path':relative,'message':label+' requires a non-empty id'})
        elif ident in claims_by_id:errors.append({'path':relative,'message':'duplicate claim id: '+ident})
        else:claims_by_id[ident]=relative
        if not isinstance(statement,str) or not statement.strip():errors.append({'path':relative,'message':label+' requires a non-empty statement'})
        if not isinstance(status,str) or status not in {'current','historical','superseded','disputed'}:errors.append({'path':relative,'message':label+' has invalid status'})
        if not claim.get('recorded_at'):
            errors.append({'path':relative,'message':label+' requires recorded_at'})
        dates={}
        for field in ('valid_from','valid_to','recorded_at'):
            value=claim.get(field)
            if value is None:continue
            try:
                if not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value:raise ValueError()
                dates[field]=date.fromisoformat(value)
            except ValueError:errors.append({'path':relative,'message':label+' '+field+' must be an ISO YYYY-MM-DD date'})
        if dates.get('valid_from') and dates.get('valid_to') and dates['valid_to']<dates['valid_from']:
            errors.append({'path':relative,'message':label+' valid_to must not precede valid_from'})
        if status=='superseded' and not claim.get('valid_to'):errors.append({'path':relative,'message':label+' with superseded status requires valid_to'})
        if claim.get('supersedes')==ident:errors.append({'path':relative,'message':label+' cannot supersede itself'})
        target=claim.get('supersedes')
        if target is not None:
            if not isinstance(target,str) or not target.strip():errors.append({'path':relative,'message':label+' supersedes must be a claim ID'})
            else:supersedes.append((relative,ident,target))
        evidence=claim.get('evidence')
        if not isinstance(evidence,list) or not evidence:
            errors.append({'path':relative,'message':label+' requires a non-empty evidence list'});continue
        for ei,item in enumerate(evidence,1):
            elabel='{} evidence {}'.format(label,ei)
            if not isinstance(item,dict):errors.append({'path':relative,'message':elabel+' must be a mapping'});continue
            source_id=item.get('source_id');version_id=item.get('version')
            if not isinstance(source_id,str) or not isinstance(version_id,str):
                errors.append({'path':relative,'message':elabel+' requires string source_id and version'});continue
            if (source_id,version_id) not in normalized_refs:
                errors.append({'path':relative,'message':elabel+' must match a source_id/version in this note sources list'})
            source=find_source(registry,source_id);version=find_version(source,version_id) if source else None
            if not source or not version:
                errors.append({'path':relative,'message':elabel+' references an unregistered source version'});continue
            locator=item.get('locator')
            if not isinstance(locator,dict):errors.append({'path':relative,'message':elabel+' requires locator.raw_heading or locator.quote'});continue
            anchors=[]
            for field in ('raw_heading','quote'):
                value=locator.get(field)
                if value is None:continue
                if not isinstance(value,str) or not value.strip():errors.append({'path':relative,'message':elabel+' locator.'+field+' must be non-empty text'})
                else:anchors.append((field,_normalized_locator(value)))
            if not anchors:errors.append({'path':relative,'message':elabel+' requires locator.raw_heading or locator.quote'});continue
            raw_path=version.get('raw_path')
            raw_hashes=version.get('raw_sha256',{})
            if not isinstance(raw_path,str) or not isinstance(raw_hashes,dict) or raw_path not in raw_hashes:
                errors.append({'path':relative,'message':elabel+' source version has no registered primary extraction snapshot'});continue
            try:
                snapshot=safe_path(workspace,raw_path)
                if not snapshot.is_file():raise ValueError('snapshot file is missing')
                snapshot_text=_normalized_locator(snapshot.read_text(encoding='utf-8',errors='replace'))
            except (OSError,ValueError) as exc:
                errors.append({'path':relative,'message':elabel+' cannot read extraction snapshot: '+str(exc)});continue
            for field,anchor in anchors:
                if anchor not in snapshot_text:
                    errors.append({'path':relative,'message':elabel+' locator.'+field+' does not match the registered extraction snapshot'})

def validate_workspace(workspace,check_secrets=False,deep=False):
    errors=[];warnings=[];skills=workspace/"skills";claims_by_id={};supersedes=[]
    if skills.exists():
        for folder in sorted(skills.iterdir()):
            if not folder.is_dir() or folder.is_symlink():continue
            path=folder/"SKILL.md"
            if not path.is_file():errors.append({"path":str(folder.relative_to(workspace)),"message":"missing SKILL.md"});continue
            data,err=_frontmatter(path)
            if err:errors.append({"path":str(path.relative_to(workspace)),"message":err});continue
            for key in ("name","description"):
                if not data.get(key):errors.append({"path":str(path.relative_to(workspace)),"message":f"missing {key}"})
            if data.get("name") and data["name"]!=folder.name:errors.append({"path":str(path.relative_to(workspace)),"message":"name must match Skill directory"})
            metadata=data.get("metadata",{})
            minimum=metadata.get("min_wbo_version") if isinstance(metadata,dict) else None
            if minimum is not None:
                try:
                    if _version_tuple(minimum)>_version_tuple(__version__):
                        errors.append({"path":str(path.relative_to(workspace)),"message":f"requires WBO {minimum} or newer; current version is {__version__}"})
                except ValueError as exc:
                    errors.append({"path":str(path.relative_to(workspace)),"message":f"invalid min_wbo_version: {exc}"})
    for item in list_workflows(workspace):
        for message in item.get("errors",[]):errors.append({"path":item["path"],"message":message})
    try:
        registry=load_registry(workspace)
        for message in verify_registry(workspace,registry,deep=deep):
            errors.append({"path":"manifests/source-registry.json","message":message})
        review=list_reviews(workspace)
        for row in review["pending_review"]:
            warnings.append({"path":row["note"],"message":f"Source update requires review: {row['source_id']} {row['referenced_version'][:12]} -> {row['latest_version'][:12]}"})
        for row in review.get("stale_report_checks",[]):
            warnings.append({"path":row["manifest"],"message":f"Report numeric manifest references older source version: {row['source_id']} {row['referenced_version'][:12]} -> {row['latest_version'][:12]}"})
    except (ValueError,KeyError,TypeError,OSError) as exc:
        errors.append({"path":"manifests/source-registry.json","message":str(exc)})
        registry={"sources":[]}
    wiki=workspace/"wiki"
    if wiki.exists():
        for path in wiki.rglob("*.md"):
            if path.is_symlink() or is_platform_metadata(path):continue
            text=path.read_text(encoding="utf-8",errors="replace")
            prose=FENCED_TILDES.sub("",FENCED_BACKTICKS.sub("",text))
            if WIKILINK.search(prose):warnings.append({"path":str(path.relative_to(workspace)),"message":"Obsidian wikilink syntax [[...]] is not checked for broken links; use standard relative Markdown links for validation."})
            if text.startswith("---"):
                data,err=_frontmatter(path)
                if err:errors.append({"path":str(path.relative_to(workspace)),"message":err})
                else:
                    relative=path.relative_to(workspace).as_posix()
                    if not data.get("title"):errors.append({"path":relative,"message":"knowledge frontmatter missing title"})
                    refs=data.get("sources",[])
                    if not isinstance(refs,list):errors.append({"path":relative,"message":"sources must be a list"})
                    else:
                        for ref in refs:
                            if not isinstance(ref,dict):
                                errors.append({"path":relative,"message":"source reference must be a mapping"});continue
                            source,messages=verify_reference(registry,ref)
                            for message in messages:
                                (errors if ref.get("version") else warnings).append({"path":relative,"message":message})
                    _validate_claims(workspace,path,data,registry,claims_by_id,supersedes,errors)
            for target in LINK.findall(text):
                target=target.strip().strip("<>")
                if not target or target.startswith(("#","http://","https://","mailto:","data:")):continue
                local=unquote(target.split("#",1)[0])
                if not local:continue
                resolved=(path.parent/local).resolve()
                if not resolved.is_relative_to(workspace.resolve()):errors.append({"path":str(path.relative_to(workspace)),"message":f"link escapes workspace: {target}"})
                elif not resolved.exists():errors.append({"path":str(path.relative_to(workspace)),"message":f"broken local link: {target}"})
    if check_secrets:
        for folder in ("wiki","knowledge","skills","workflows","templates","raw","materials","inbox","outputs"):
            root=workspace/folder
            if not root.exists():continue
            for path in root.rglob("*"):
                if not path.is_file() or path.is_symlink() or path.stat().st_size>2_000_000:continue
                try:text=path.read_text(encoding="utf-8")
                except UnicodeDecodeError:continue
                for pattern,label in SECRET:
                    if pattern.search(text):errors.append({"path":str(path.relative_to(workspace)),"message":f"possible {label}; review manually"})
    for relative,ident,target in supersedes:
        if target not in claims_by_id:errors.append({'path':relative,'message':'claim {} supersedes unknown claim ID: {}'.format(ident,target)})
        else:
            chain={claim_id:parent for _,claim_id,parent in supersedes}
            seen={ident};current=target
            while current in chain:
                if current in seen:
                    errors.append({'path':relative,'message':'claim {} creates a supersedes cycle'.format(ident)});break
                seen.add(current);current=chain[current]
    from .plugins import validate_active_plugin_set
    plugin_state=validate_active_plugin_set(workspace)
    for message in plugin_state["errors"]:
        errors.append({"path":"manifests/plugins-lock.json","message":message})
    for message in plugin_state["warnings"]:
        warnings.append({"path":"manifests/plugins-lock.json","message":message})
    from .metrics import load_metrics_catalog
    metrics_state=load_metrics_catalog(workspace)
    for message in metrics_state["errors"]:
        errors.append({"path":"metrics","message":message})
    from .report_numeric import validate_report_manifest
    report_manifests=[]
    for folder in ("report-checks","outputs"):
        root=workspace/folder
        if root.exists() and not root.is_symlink():
            report_manifests.extend(sorted(root.rglob("*.numeric.yaml")))
            report_manifests.extend(sorted(root.rglob("*.numeric.yml")))
    for manifest_path in report_manifests:
        if is_platform_metadata(manifest_path):continue
        if manifest_path.is_symlink():
            errors.append({"path":str(manifest_path.relative_to(workspace)),"message":"symbolic-link report manifest is not allowed"})
            continue
        numeric=validate_report_manifest(workspace,manifest_path.relative_to(workspace))
        for message in numeric["errors"]:
            errors.append({"path":str(manifest_path.relative_to(workspace)),"message":message})
        for message in numeric["warnings"]:
            warnings.append({"path":str(manifest_path.relative_to(workspace)),"message":message})
    from .data_quality import validate_data_quality
    from .query_receipt import create_query_receipt
    from .report_evidence import validate_report_evidence
    for folder in ("report-checks", "outputs"):
        root = workspace / folder
        if not root.exists() or root.is_symlink():
            continue
        for kind, validator in (("quality", validate_data_quality),
                                ("receipt", create_query_receipt),
                                ("evidence", validate_report_evidence)):
            paths = sorted([*root.rglob(f"*.{kind}.yaml"), *root.rglob(f"*.{kind}.yml")])
            for manifest in paths:
                if is_platform_metadata(manifest):
                    continue
                relative = manifest.relative_to(workspace).as_posix()
                result = validator(workspace, relative)
                for item in result["errors"]:
                    errors.append({"path": relative, "message": item["message"]})
    warnings.extend(_skill_drift(workspace))
    return {"ok":not errors,"errors":errors,"warnings":warnings,"error_count":len(errors),"warning_count":len(warnings)}
