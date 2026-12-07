from __future__ import annotations
import difflib,shutil,uuid,os
from datetime import datetime,timezone
from pathlib import Path
from .util import sha256_file

def _tree_hashes(root):
    return {path.relative_to(root).as_posix():sha256_file(path) for path in root.rglob("*") if path.is_file() and not path.is_symlink()}
def _contains_symlink(root):
    return root.is_symlink() or any(path.is_symlink() for path in root.rglob("*"))
def skill_update(workspace,builtin_root,name,apply=False):
    if not name or "/" in name or "\\" in name or name in {".",".."}:raise ValueError("Skill name must be a single directory name.")
    builtin=builtin_root.resolve();raw_source=builtin_root/name
    if raw_source.is_symlink():raise ValueError("Built-in Skill must not be a symbolic link.")
    source=raw_source.resolve()
    if not source.is_relative_to(builtin) or not (source/"SKILL.md").is_file():raise FileNotFoundError(f"Built-in Skill not found: {name}")
    if _contains_symlink(source):raise ValueError("Built-in Skill contains a symbolic link; refusing to copy it.")
    target_root=workspace/"skills"
    if target_root.is_symlink() or not target_root.resolve().is_relative_to(workspace.resolve()):raise ValueError("Workspace skills directory escapes workspace.")
    target=target_root/name
    if target.is_symlink():raise ValueError("Refusing to update a symbolic-link Skill.")
    if target.is_dir() and _contains_symlink(target):raise ValueError("Workspace Skill contains a symbolic link; refusing to replace it.")
    source_hashes=_tree_hashes(source);target_hashes=_tree_hashes(target) if target.is_dir() else {}
    changed=sorted(path for path in set(source_hashes)|set(target_hashes) if source_hashes.get(path)!=target_hashes.get(path))
    if not changed:return {"status":"current","name":name,"changed_files":[]}
    diff=[]
    for relative in changed:
        old=target/relative;new=source/relative
        try:
            old_lines=old.read_text(encoding="utf-8").splitlines(keepends=True) if old.is_file() else []
            new_lines=new.read_text(encoding="utf-8").splitlines(keepends=True) if new.is_file() else []
            diff.extend(difflib.unified_diff(old_lines,new_lines,fromfile=f"workspace/{name}/{relative}",tofile=f"builtin/{name}/{relative}"))
        except UnicodeDecodeError:diff.append(f"Binary file changed: {relative}\n")
    if not apply:return {"status":"preview","name":name,"changed_files":changed,"diff":"".join(diff),"apply_required":True}
    target_root.mkdir(parents=True,exist_ok=True)
    temp=target_root/f".{name}.wbo-update-{uuid.uuid4().hex}"
    try:shutil.copytree(source,temp)
    except Exception:
        if temp.exists():shutil.rmtree(temp)
        raise
    backup=None
    if target.exists():
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_root=workspace/".wbo"/"backups"/"skills"/name;backup_root.mkdir(parents=True,exist_ok=True)
        backup=backup_root/f"{stamp}-{uuid.uuid4().hex[:8]}"
        target.rename(backup)
    try:temp.rename(target)
    except Exception:
        if backup and backup.exists() and not target.exists():backup.rename(target)
        if temp.exists():shutil.rmtree(temp)
        raise
    return {"status":"updated","name":name,"changed_files":changed,"backup":backup.relative_to(workspace).as_posix() if backup else None}

def detect_skill_targets():
    override=os.environ.get("WBO_SKILLS_DIR")
    if override:return [{"client":"WBO_SKILLS_DIR","path":str(Path(override).expanduser().resolve())}]
    home=Path.home()
    candidates=[("Agent Skills",home/".agents"/"skills"),("Codex",Path(os.environ.get("CODEX_HOME",str(home/".codex")))/"skills"),("Claude Code",home/".claude"/"skills"),("Cursor",home/".cursor"/"skills"),("Gemini CLI",home/".gemini"/"skills")]
    found=[];seen=set()
    for label,path in candidates:
        if path.is_symlink():continue
        if (path.is_dir() or path.parent.is_dir()) and path.resolve() not in seen:
            seen.add(path.resolve());found.append({"client":label,"path":str(path.resolve())})
    return found

def export_skills(workspace,destination,name=None,sync=False,apply=False):
    if name and ("/" in name or "\\" in name or name in {".",".."}):raise ValueError("Invalid Skill name")
    source_root=workspace/"skills"
    if source_root.is_symlink() or destination.is_symlink():raise ValueError("Unsafe Skill directory")
    if destination.resolve()==source_root.resolve() or destination.resolve().is_relative_to(source_root.resolve()):
        raise ValueError("Export destination must be outside workspace skills/")
    folders=[source_root/name] if name else sorted(source_root.iterdir());results=[]
    for source in folders:
        if not source.is_dir() or not (source/"SKILL.md").is_file():
            if name:raise FileNotFoundError(f"Skill not found: {name}")
            continue
        target=destination/source.name
        if _contains_symlink(source) or (target.exists() and _contains_symlink(target)):raise ValueError("Linked Skill trees are not supported")
        a=_tree_hashes(source);b=_tree_hashes(target) if target.is_dir() else {}
        changed=sorted(k for k in a if a[k]!=b.get(k))
        if target.exists() and not sync:
            results.append({"name":source.name,"status":"exists","path":str(target)});continue
        item={"name":source.name,"status":"preview" if changed else "current","path":str(target),"changed_files":changed,"local_only_preserved":sorted(set(b)-set(a))}
        if changed and not apply:
            diff=[]
            for relative in changed:
                try:
                    old=(target/relative).read_text(encoding="utf-8").splitlines(keepends=True) if (target/relative).is_file() else []
                    new=(source/relative).read_text(encoding="utf-8").splitlines(keepends=True)
                    diff.extend(difflib.unified_diff(old,new,fromfile="current/"+relative,tofile="proposed/"+relative))
                except UnicodeDecodeError:diff.append("Binary change: "+relative+"\n")
            item["diff"]="".join(diff)
        if changed and apply:
            destination.mkdir(parents=True,exist_ok=True)
            stage=destination/(".wbo-stage-"+uuid.uuid4().hex);backup=None
            try:
                if target.exists():
                    if not target.is_dir():raise ValueError("Skill target is not a directory")
                    shutil.copytree(target,stage);shutil.copytree(source,stage,dirs_exist_ok=True)
                    backup=destination/".wbo-backups"/source.name/uuid.uuid4().hex
                    backup.parent.mkdir(parents=True,exist_ok=True);target.rename(backup)
                else:shutil.copytree(source,stage)
                stage.rename(target);item["status"]="synced" if backup else "exported"
                if backup:item["backup"]=str(backup)
            except Exception:
                if backup and backup.exists() and not target.exists():backup.rename(target)
                raise
            finally:
                if stage.exists():shutil.rmtree(stage,ignore_errors=True)
        results.append(item)
    return {"destination":str(destination.resolve()),"skills":results}
