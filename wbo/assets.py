from __future__ import annotations
import difflib,shutil,uuid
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
