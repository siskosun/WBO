import re
from urllib.parse import unquote
from .workflow import list_workflows
from .source_registry import load_registry,verify_registry,verify_reference
from .review import list_reviews
import yaml
from . import __version__
from .workspace import builtin_skills
from .util import sha256_file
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
        def hashes(root):
            return {p.relative_to(root).as_posix():sha256_file(p) for p in root.rglob('*') if p.is_file() and not p.is_symlink()}
        if hashes(source)!=hashes(target):
            warnings.append({'path':f'skills/{source.name}','message':'Built-in Skill differs from the installed package; run wbo skills check/update and wbo skills export --sync'})
    return warnings
def validate_workspace(workspace,check_secrets=False,deep=False):
    errors=[];warnings=[];skills=workspace/"skills"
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
    except (ValueError,KeyError,TypeError,OSError) as exc:
        errors.append({"path":"manifests/source-registry.json","message":str(exc)})
        registry={"sources":[]}
    wiki=workspace/"wiki"
    if wiki.exists():
        for path in wiki.rglob("*.md"):
            if path.is_symlink():continue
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
    warnings.extend(_skill_drift(workspace))
    return {"ok":not errors,"errors":errors,"warnings":warnings,"error_count":len(errors),"warning_count":len(warnings)}
